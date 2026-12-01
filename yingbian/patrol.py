"""主动巡检：不等用户开口，先发现"该改计划了"。

这是产品的核心创新点所在。
  别人的产品：用户发现出问题了 → 打开 App → 手动改
  我们：App 定时自己看一遍 → 发现要改 → 告诉用户 → 一键改

巡检查什么（全部基于确定性数据，不调模型）：
  1. 落后：你人还停在上一站，时间已经过了下一站的计划开始（需要有位置）
  2. 天气：行程所在地正在下雨，而且后面有点在户外
  3. 收口：离最晚进入时间不够逛完它了（"今天可能去不成"）

输出是"提醒清单"，每条都能带上"能怎么改"（复用 repair），
所以巡检本身就是可执行的，不是只弹个感叹号。
"""

from __future__ import annotations

from typing import Any

from .models import Node, Plan, format_time
from .weather import fetch_weather

RAIN_ALERT = 0.6          # 降雨概率超过这个就提醒
CLOSING_WARN_MIN = 40     # 离最晚进入时间不足这么多分钟就提醒


def _alert(
    kind: str,
    title: str,
    detail: str,
    node_id: str | None = None,
    severity: str = "info",
    action: str = "",
) -> dict[str, Any]:
    return {
        "kind": kind,
        "title": title,
        "detail": detail,
        "nodeId": node_id,
        "severity": severity,      # info | warn | urgent
        "action": action,
    }


def _point(node: Node) -> tuple[float, float] | None:
    poi = getattr(node, "poi", None) or {}
    lat, lng = poi.get("lat"), poi.get("lng")
    if lat and lng:
        return float(lat), float(lng)
    return None


def _check_behind(plan: Plan, now: int, lat: float | None, lng: float | None) -> list[dict]:
    if lat is None or lng is None:
        return []
    from .location import locate

    result = locate(plan, lat, lng, now)
    if result.get("status") != "behind":
        return []
    drift = result.get("driftMinutes") or 0
    return [
        _alert(
            kind="behind",
            title=f"你可能赶不上了：落后 {drift} 分钟",
            detail=result.get("message", ""),
            node_id=result.get("shouldNodeId"),
            severity="urgent" if drift >= 30 else "warn",
            action="我有两套改法，点开看",
        )
    ]


def _check_weather(plan: Plan) -> list[dict]:
    located = [node for node in plan.nodes if not node.dropped and _point(node)]
    if not located:
        return []
    lat, lng = _point(located[0])  # type: ignore[misc]
    try:
        weather = fetch_weather(f"{lat:.6f}", f"{lng:.6f}")
    except Exception:
        return []

    chance = weather.get("rainChance") or 0
    try:
        chance = float(chance)
    except (TypeError, ValueError):
        return []
    if chance < RAIN_ALERT:
        return []

    outdoor = [node for node in located if not node.indoor and not node.confirmed]
    if not outdoor:
        return []

    names = "、".join(node.title for node in outdoor[:3])
    return [
        _alert(
            kind="weather",
            title=f"行程地点降雨概率 {round(chance * 100)}%",
            detail=f"「{names}」是户外点，可能受影响",
            node_id=outdoor[0].id,
            severity="warn",
            action="看看要不要换成室内方案",
        )
    ]


def _check_closing(plan: Plan, now: int) -> list[dict]:
    """来不及了：离最晚进入时间只剩 X 分钟，但逛完它要 Y 分钟。

    这比"还有 40 分钟到点"有用 —— 它回答的是"今天这个点还去得成吗"。
    """
    alerts: list[dict] = []
    candidates = sorted(
        (
            node
            for node in plan.nodes
            if not node.dropped and node.window_latest and node.end > now
        ),
        key=lambda node: node.window_latest or 0,
    )
    for node in candidates[:2]:
        latest = node.window_latest or 0
        remain = latest - now
        need = node.end - node.start
        if remain <= 0:
            continue
        if remain < need:
            alerts.append(
                _alert(
                    kind="closing",
                    title=f"「{node.title}」今天可能去不成了",
                    detail=(
                        f"最晚 {format_time(latest)} 进去，现在只剩 {remain} 分钟，"
                        f"而逛完要 {need} 分钟"
                    ),
                    node_id=node.id,
                    severity="urgent" if remain < need // 2 else "warn",
                    action="要不要去掉或换成附近别的地方",
                )
            )
    return alerts



# 到达半径按地点大小定（见 location.arrive_radius）；这里保留常量只是兼容旧引用
ARRIVE_RADIUS_M = 350
# 集合点常常是一个大校区/大景区的地名，坐标只是其中一个点；
# 判定半径放得比普通景点宽，否则人站在校园另一头永远不算"到"。
MEET_ARRIVE_RADIUS_M = 800
LATE_START_MIN = 0        # 计划开始时间一到还没打卡，就提醒；不再留 10 分钟宽限


def _is_meet(node: Node) -> bool:
    """集合/出发节点：只用来判断"人到了没有"，不参与迟到催促。"""
    return node.id.endswith("_meet")


def _today_nodes(plan: Plan, today: str | None) -> list[Node]:
    """只关心"今天"的站点：跨天行程里把昨天的站拿来提醒就是打扰。"""
    nodes = [n for n in plan.nodes if not n.dropped and not n.overnight]
    if not today:
        return nodes
    return [n for n in nodes if (n.date or plan.date) == today]


def _check_arrived_near(
    plan: Plan,
    now: int,
    lat: float | None,
    lng: float | None,
    arrived: set[str],
    today: str | None,
) -> list[dict]:
    """人已经到了某站附近，就主动确认 —— 不让用户自己点。"""
    if lat is None or lng is None:
        return []
    from .poi import distance_m

    best: tuple[float, Node] | None = None
    for node in _today_nodes(plan, today):
        if not _checkable(node):
            continue
        point = _point(node)
        if point is None or node.id in arrived:
            continue
        # 只用坐标算距离，不需要构造 Poi
        from math import asin, cos, radians, sin, sqrt

        node_lat, node_lng = point
        dlat = radians(node_lat - lat)
        dlng = radians(node_lng - lng)
        h = sin(dlat / 2) ** 2 + cos(radians(lat)) * cos(radians(node_lat)) * sin(dlng / 2) ** 2
        meters = 2 * 6371000.0 * asin(sqrt(h))
        from .location import arrive_radius as _arrive_radius

        radius = _arrive_radius(node)
        if meters <= radius and (best is None or meters < best[0]):
            best = (meters, node)

    if best is None:
        return []
    meters, node = best
    return [
        _alert(
            kind="arrived",
            title=f"你已到「{node.title}」",
            detail=f"定位显示你在这附近（约 {round(meters)} 米），确认一下到达？",
            node_id=node.id,
            severity="info",
            action="确认到达",
        )
    ]


def _checkable(node: Node) -> bool:
    """只有真正要“到一下”的站点才催：交通段和过夜占位不算。"""
    return not node.overnight and node.type in {"place", "reservation"}


def _check_late_start(
    plan: Plan,
    now: int,
    arrived: set[str],
    today: str | None,
) -> list[dict]:
    """没按时到：计划开始时间过了还没勾选到达。不需要定位也能判断。"""
    checkable = [node for node in _today_nodes(plan, today) if _checkable(node)]
    # 一天已经结束（最后一站结束 30 分钟后）就不再催“没到”，免得半夜弹窗
    if not checkable or now > max(node.end for node in checkable) + 30:
        return []
    overdue: list[tuple[int, Node]] = []
    for node in checkable:
        if node.id in arrived:
            continue
        # 只提醒"真正要去的地方"：交通段、集合点、住宿占位都不是
        if _is_meet(node):
            continue
        if not node.poi or node.type not in {"place", "reservation"}:
            continue
        if now >= node.start + LATE_START_MIN:
            overdue.append((now - node.start, node))
    if not overdue:
        return []
    overdue.sort(key=lambda item: item[0])
    late_min, node = overdue[0]
    return [
        _alert(
            kind="late_start",
            title=f"「{node.title}」还没到（原定 {format_time(node.start)}）",
            detail=(
                f"计划 {format_time(node.start)} 开始，现在还没看到你打卡。到了就勾一下；"
                "来不及的话我可以给两套改法"
                if late_min <= 1
                else f"现在已经过了 {late_min} 分钟。到了就勾一下；"
                "来不及的话我可以给两套改法"
            ),
            node_id=node.id,
            severity="urgent" if late_min >= 30 else "warn",
            action="看看怎么改",
        )
    ]


def patrol(
    plan: Plan,
    now_minutes: int,
    lat: float | None = None,
    lng: float | None = None,
    arrived: list[str] | None = None,
    today: str | None = None,
) -> dict[str, Any]:
    """跑一遍巡检，返回"要不要打扰用户"以及为什么。"""
    done = {str(x) for x in (arrived or []) if str(x).strip()}
    alerts: list[dict] = []
    near = _check_arrived_near(plan, now_minutes, lat, lng, done, today)
    alerts.extend(near)
    # 人已经站在这一站门口了，就别再说还没到 —— 两条同时出现自相矛盾
    at_place = {a.get("nodeId") for a in near if a.get("nodeId")}
    alerts.extend(_check_late_start(plan, now_minutes, done | at_place, today))
    alerts.extend(_check_behind(plan, now_minutes, lat, lng))
    alerts.extend(_check_closing(plan, now_minutes))
    alerts.extend(_check_weather(plan))

    order = {"urgent": 0, "warn": 1, "info": 2}
    alerts.sort(key=lambda item: order.get(item["severity"], 9))

    top = alerts[0]["severity"] if alerts else "none"
    return {
        "needsAttention": bool(alerts),
        "severity": top,
        "alerts": alerts,
        "checkedAt": format_time(now_minutes),
        "summary": (
            alerts[0]["title"]
            if alerts
            else "一切正常，按计划走就行"
        ),
    }
