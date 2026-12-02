"""指针 + 围栏 + 停留：把"到点识别"收敛成唯一一套判定。

现在的毛病是三处各判一套（location 一套半径、patrol 一套半径、客户端又一套弹窗），
改一处另两处不跟。这个模块只做一件事：

    喂坐标 + 时间 → 告诉你这一站算不算"到了"

规则（电子导游的通行做法）：
  1. 只看「当前站」和「下一站」，不看全图 —— 行程是序列，你在第 2 站
     附近不可能是"到了第 7 站"。
  2. 进围栏不算到，**停留够久**才算到（dwell）。密集街区里路过 A 店
     去 B 店，只有真正停下来的那家会触发。
  3. 半径按地方大小，但比"点判定"小得多：小半径 + 停留，才能分辨
     相隔几十米的两家店。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import Node, Plan, format_time
from .poi import distance_m
from .location import MEET_ARRIVE_RADIUS_M

# 每种场景的（半径米，停留分钟）
GEOFENCE = {
    # 集合点常写成"某大学/某校区/某景区"这种一大片地名，坐标只是其中一个点。
    # 这里必须跟 location.py 的 MEET_ARRIVE_RADIUS_M 一致；缩到 150 米会让人
    # 站在校区里也永远判不到。
    "meet": (MEET_ARRIVE_RADIUS_M, 1),
    "mall": (80, 3),
    "street": (200, 2),
    "park": (300, 3),
    "resort": (500, 5),
    "campus": (500, 2),
    "default": (150, 2),
}

_MALL_WORDS = ("商场", "广场", "中心", "大厦", "购物")
_STREET_WORDS = ("街", "路", "坊", "巷", "古镇", "步行")
_RESORT_WORDS = ("度假区", "乐园", "动物园", "山", "湿地", "景区", "公园")
_CAMPUS_WORDS = ("大学", "学院", "校区", "学校")

# 人不在当前站附近、而这一站的时间又已经过去这么久，就认为他跳过了这站。
SKIP_GRACE_MIN = 5
# 比计划开始时间早这么多也算"到了"，避免早到几分钟一直不弹。
EARLY_MIN = 10


def _fence_override(node: Node) -> tuple[int, int] | None:
    """计划里给某一站写死的围栏：poi.fence = {"radiusM": 120, "dwellMin": 2}

    关键词猜不准的地方（「大学城北(地铁站)」名字里有“大学”，按校园 500 米算就太宽）
    直接写在点位里，优先级最高。参数不合法就当没写。
    """
    raw = (node.poi or {}).get("fence")
    if not isinstance(raw, dict):
        return None
    try:
        radius = int(raw.get("radiusM") or 0)
        dwell = int(raw.get("dwellMin") or 0)
    except (TypeError, ValueError):
        return None
    if radius <= 0 or dwell <= 0:
        return None
    return radius, dwell


def geofence_for(node: Node) -> tuple[int, int]:
    """这一站的（半径, 停留分钟）。点位里写了 fence 就用点位里的。"""
    override = _fence_override(node)
    if override is not None:
        return override
    if str(node.id).endswith("_meet"):
        return GEOFENCE["meet"]
    title = f"{node.title} {(node.poi or {}).get('category', '')}"
    if any(w in title for w in _CAMPUS_WORDS):
        return GEOFENCE["campus"]
    # 公园/景区先判：「中心湖公园」这种名字里带“中心”，按商场 80 米算会永远判不到
    if any(w in title for w in _RESORT_WORDS):
        return GEOFENCE["resort"]
    if any(w in title for w in _MALL_WORDS):
        return GEOFENCE["mall"]
    if any(w in title for w in _STREET_WORDS):
        return GEOFENCE["street"]
    return GEOFENCE["default"]


@dataclass
class CursorState:
    """一份行程的"我在哪"状态（存在内存，重启丢，够演示用）。"""

    current_id: str = ""
    candidate_id: str = ""              # 上次命中的站：换站时停留时间要重算
    entered_at: int | None = None       # 进入当前站围栏的时间（分钟）
    confirmed: set[str] = field(default_factory=set)
    pending: dict[str, Any] | None = None


_STATES: dict[str, CursorState] = {}


def state_for(plan_id: str) -> CursorState:
    if plan_id not in _STATES:
        _STATES[plan_id] = CursorState()
    return _STATES[plan_id]


def _today(plan: Plan, today: str) -> list[Node]:
    nodes = [
        n for n in plan.nodes
        if not n.dropped and not n.overnight and n.poi
    ]
    if not nodes:
        return []
    # 跟 location._active_day 一个口径：今天不在行程区间内时，落到行程的
    # 第一天（还没出发）或最后一天（已经结束），不要把几天的站点混在一起。
    start = plan.date or ""
    end = plan.end_date or start
    day = today or start
    if start and end and not (start <= day <= end):
        day = start if day < start else end
    same = [n for n in nodes if (n.date or plan.date) == day]
    return sorted(same, key=lambda n: n.start)


def _point(node: Node) -> tuple[float, float] | None:
    poi = node.poi or {}
    if poi.get("lat") and poi.get("lng"):
        return float(poi["lat"]), float(poi["lng"])
    return None


def tick(
    plan: Plan,
    plan_id: str,
    lat: float,
    lng: float,
    now_minutes: int,
    today: str,
) -> dict[str, Any]:
    """跑一次判定。

    返回：
      {
        "cursor": 当前站 id,
        "candidate": 命中的站 id 或 None,
        "phase": "outside" | "inside" | "dwell_ok",
        "distanceM": 到候选站的距离,
        "radiusM" / "dwellMin": 该站的围栏参数,
        "prompt": 是否该弹窗（dwell 达标且未确认）,
        "message": 一句人话,
      }
    """
    state = state_for(plan_id)
    nodes = _today(plan, today)
    if not nodes:
        return {"cursor": "", "candidate": None, "phase": "outside", "prompt": False,
                "message": "今天没有可判定的站点"}

    # 指针只看还没确认的站：先确认了第三站，也不会被第一站卡住。
    pending = [n for n in nodes if n.id not in state.confirmed]
    if not pending:
        state.current_id = ""
        return {
            "cursor": "",
            "candidate": None,
            "phase": "outside",
            "prompt": False,
            "message": "今天的站点都已经确认过了",
        }

    index = 0
    best: tuple[float, Node, int, int] | None = None
    while True:
        head = pending[index]
        # 窗口 = 当前站 + 下一站
        window = pending[index:index + 2]
        best = None
        for node in window:
            # 只有"跳过前面的站之后"才按开始时间卡：原来就在当前窗口里的
            # 下一站允许提前进围栏（只是停留不够不弹）。
            if index > 0 and node.start > now_minutes + EARLY_MIN:
                continue
            point = _point(node)
            if point is None:
                continue
            meters = distance_m(
                type("P", (), {"lat": lat, "lng": lng})(),   # 极简坐标对象
                type("P2", (), {"lat": point[0], "lng": point[1]})(),
            )
            radius, dwell = geofence_for(node)
            if meters <= radius and (best is None or meters < best[0]):
                best = (meters, node, radius, dwell)

        if best is not None:
            break

        # 人不在当前站附近，而这一站的时间已经过完了 —— 说明他跳过这站
        # 往前走了，指针要跟上；否则漏打卡一次，后面到了也永远不弹。
        if (
            index + 1 < len(pending)
            and head.end
            and now_minutes > int(head.end) + SKIP_GRACE_MIN
        ):
            index += 1
            continue
        break

    state.current_id = pending[index].id

    if best is None:
        state.entered_at = None
        state.candidate_id = ""
        return {
            "cursor": state.current_id,
            "candidate": None,
            "phase": "outside",
            "distanceM": None,
            "prompt": False,
            "message": "还没进入这一站的判定范围",
        }

    meters, node, radius, dwell = best
    # 候选站换了（例如从集合点走到第一个景点），停留时间必须从头算 ——
    # 否则新站会继承上一站的停留时长，人一进门就被判"已经待够了"。
    if state.candidate_id != node.id:
        state.candidate_id = node.id
        state.entered_at = now_minutes
    elif state.entered_at is None:
        state.entered_at = now_minutes
    stayed = now_minutes - (state.entered_at or now_minutes)
    dwell_ok = stayed >= dwell
    already = node.id in state.confirmed

    phase = "dwell_ok" if dwell_ok else "inside"
    prompt = dwell_ok and not already
    return {
        "cursor": state.current_id,
        "candidate": node.id,
        "candidateTitle": node.title,
        "phase": phase,
        "distanceM": int(meters),
        "radiusM": radius,
        "dwellMin": dwell,
        "stayedMin": stayed,
        "prompt": prompt,
        "message": (
            f"你已在「{node.title}」停留 {stayed} 分钟，确认到达？"
            if prompt else
            f"你在「{node.title}」附近（{int(meters)} 米），停留 {stayed}/{dwell} 分钟"
        ),
    }


def confirm(plan_id: str, node_id: str) -> None:
    """用户确认到达：记下并把指针推过去。"""
    state = state_for(plan_id)
    state.confirmed.add(node_id)
    state.entered_at = None
    state.candidate_id = ""
    state.pending = None
    if state.current_id == node_id:
        state.current_id = ""
