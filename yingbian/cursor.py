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

# 每种场景的（半径米，停留分钟）
GEOFENCE = {
    "meet": (150, 1),
    "mall": (80, 3),
    "street": (200, 2),
    "park": (300, 3),
    "resort": (500, 5),
    "default": (150, 2),
}

_MALL_WORDS = ("商场", "广场", "中心", "大厦", "购物")
_STREET_WORDS = ("街", "路", "坊", "巷", "古镇", "步行")
_RESORT_WORDS = ("度假区", "乐园", "动物园", "山", "湿地", "景区", "公园")


def geofence_for(node: Node) -> tuple[int, int]:
    """这一站的（半径, 停留分钟）。"""
    if str(node.id).endswith("_meet"):
        return GEOFENCE["meet"]
    title = f"{node.title} {(node.poi or {}).get('category', '')}"
    if any(w in title for w in _MALL_WORDS):
        return GEOFENCE["mall"]
    if any(w in title for w in _RESORT_WORDS):
        return GEOFENCE["resort"]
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
    same = [n for n in nodes if (n.date or plan.date) == today]
    return sorted(same or nodes, key=lambda n: n.start)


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

    # 指针：默认停在第一个未确认的站
    index = next((i for i, n in enumerate(nodes) if n.id not in state.confirmed), 0)
    state.current_id = nodes[index].id

    # 窗口 = 当前站 + 下一站
    window = nodes[index:index + 2]

    best: tuple[float, Node, int, int] | None = None
    for node in window:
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
