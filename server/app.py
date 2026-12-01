"""W2 contract server: 6 endpoints over the W1 engine.

Run:
    uvicorn server.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import json
import re
import os
import socket
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from yingbian import Event, load_plan, propagate, repair
from yingbian.ai import (
    available as ai_available,
    explain_scheme,
    parse_event as ai_parse_event,
    parse_preferences as ai_parse_preferences,
)
from yingbian.collab import SCHEMES, STATE as COLLAB
from yingbian.generate import Preferences, generate
from yingbian.location import checkin as location_checkin
from yingbian.location import locate as location_locate
from yingbian.models import Plan, PlanError, format_time, parse_time
from yingbian.poi import Poi, choose_route, find_by_name, search_candidates
from yingbian.regions import load_regions
from yingbian.patrol import patrol as run_patrol
from yingbian.discovery import start as start_discovery
from yingbian.edit import add_node as plan_add_node
from yingbian.edit import remove_node as plan_remove_node
from yingbian.repair import RepairResult, apply_actions
from yingbian.weather import fetch_weather


app = FastAPI(title="应变 API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE = load_plan()

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
# 内置示范计划放 data/plan-*.json；用户生成/保存的计划放 data/plans/，
# 这样"我的计划"首页在重启后仍然有历史记录，演示不会一重启就清空。
PLAN_DIR = DATA_DIR / "plans"
PLAN_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

PLANS: dict[str, Any] = {}
VERSIONS: dict[str, list[Any]] = {}


def _register(plan: Any, source: str) -> None:
    PLANS[plan.plan_id] = plan.clone()
    VERSIONS[plan.plan_id] = [plan.clone()]
    count = len([n for n in plan.nodes if not getattr(n, "dropped", False)])
    print(f"[plan] 已加载 {plan.plan_id:<24} {source:<20} {count} 节点")


def persist(plan: Any) -> Path:
    """把计划写进 data/plans/，让首页的"历史记录"是真的存下来的"""
    path = PLAN_DIR / f"{plan.plan_id}.json"
    path.write_text(
        json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


for _f in sorted(DATA_DIR.glob("plan-*.json")):
    try:
        _p = load_plan(_f)
    except Exception as _exc:  # 单个文件坏了不影响启动
        print(f"[warn] 跳过 {_f.name}: {_exc}")
        continue
    _register(_p, _f.name)

for _f in sorted(PLAN_DIR.glob("*.json")):
    try:
        _p = load_plan(_f)
    except Exception as _exc:
        print(f"[warn] 跳过 {_f.name}: {_exc}")
        continue
    _register(_p, "data/plans/" + _f.name)

if BASE.plan_id not in PLANS:
    PLANS[BASE.plan_id] = BASE.clone()
    VERSIONS[BASE.plan_id] = [BASE.clone()]




def _ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _plan_or_404(plan_id: str):
    plan = PLANS.get(plan_id)
    if plan is None:
        return None
    return plan


def _error(code: str, message: str, status: int = 400) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


def _log_generate(kind: str, body: dict, exc: Exception | None = None) -> None:
    """把生成请求和失败堆栈写到 logs/generate.log，方便复现手机端失败。"""
    record = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "kind": kind,
        "body": body,
    }
    if exc is not None:
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["traceback"] = traceback.format_exc()
    try:
        with (LOG_DIR / "generate.log").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass


@app.exception_handler(PlanError)
async def plan_error_handler(_, exc: PlanError):
    return _error("PLAN_INVALID", str(exc))


@app.get("/", response_class=HTMLResponse)
def index():
    """服务状态页：服务端直接渲染，不依赖前端脚本。

    排查网络时打开 http://<ip>:8000/ 就能看到：服务是否活着、
    手机该填哪个地址、有哪些行程。演示时也比一坨 JSON 体面。
    """
    plans = sorted(
        (plan for plan in PLANS.values() if plan is not None),
        key=lambda p: p.plan_id,
        reverse=True,
    )

    rows = []
    for plan in plans[:20]:
        locked = len([node for node in plan.nodes if node.confirmed])
        rows.append(
            "<tr>"
            f'<td><a href="/api/plan/{plan.plan_id}">{_esc(plan.title)}</a></td>'
            f'<td class="mono">{_esc(plan.plan_id)}</td>'
            f'<td class="num">{len(plan.nodes)} 节点</td>'
            f'<td class="num">{locked} 锁定</td>'
            "</tr>"
        )
    table = (
        '<table><thead><tr><th>标题</th><th>ID</th><th class="num">规模</th>'
        '<th class="num">锁定</th></tr></thead><tbody>'
        + ("".join(rows) if rows else '<tr><td colspan="4">还没有行程</td></tr>')
        + "</tbody></table>"
    )

    addrs = _local_ipv4()
    if addrs:
        address_html = "".join(
            f'<div class="addr">http://{_esc(str(item["ip"]))}:8000</div>' for item in addrs
        )
    else:
        address_html = '<div class="addr">未发现可用 IPv4（检查 Wi-Fi）</div>'

    html = f"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>应变 · 服务状态</title>
<style>
  :root{{--ink:#16161a;--muted:#6b7280;--line:#e8e6ef;--accent:#6d4aff;--ok:#15803d;--bg:#faf9fc}}
  *{{box-sizing:border-box}}
  body{{margin:0;padding:24px 18px 48px;background:var(--bg);color:var(--ink);
       font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans CJK SC",sans-serif}}
  .wrap{{max-width:820px;margin:0 auto}}
  h1{{font-size:22px;margin:0 0 6px}}
  .badge{{display:inline-block;margin-left:8px;padding:2px 10px;border-radius:999px;
         font-size:12px;font-weight:600;background:#e8f6ee;color:var(--ok);vertical-align:middle}}
  .sub{{color:var(--muted);font-size:13px;margin-bottom:22px}}
  .card{{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px 18px;
        margin-bottom:14px;box-shadow:0 1px 2px rgba(22,22,26,.04)}}
  .card h2{{font-size:12px;letter-spacing:.6px;text-transform:uppercase;color:var(--muted);
          margin:0 0 10px;font-weight:700}}
  .addr{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:16px;color:var(--accent);
        word-break:break-all;margin-bottom:4px}}
  .hint{{font-size:12px;color:var(--muted)}}
  table{{width:100%;border-collapse:collapse;font-size:13px}}
  th,td{{text-align:left;padding:9px 6px;border-bottom:1px solid var(--line)}}
  th{{color:var(--muted);font-size:12px;font-weight:600}}
  tr:last-child td{{border-bottom:0}}
  td.num{{text-align:right;font-variant-numeric:tabular-nums;color:var(--muted)}}
  .mono{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;color:var(--muted)}}
  a{{color:var(--accent);text-decoration:none}}
  a:hover{{text-decoration:underline}}
  .links a{{display:inline-block;margin:0 14px 6px 0;font-size:13px}}
</style></head><body><div class="wrap">
  <h1>应变<span class="badge">服务运行中</span></h1>
  <div class="sub">周末游玩与短途旅行 · 行程变化助手 · 共 {len(plans)} 份行程</div>

  <div class="card">
    <h2>手机 / 平板填这个地址</h2>
    {address_html}
    <div class="hint">App → 设置 → 服务器地址 填上面这一行；或点「自动寻找」让它自己找。</div>
  </div>

  <div class="card">
    <h2>行程（最近 20 份）</h2>
    {table}
  </div>

  <div class="card links">
    <h2>接口</h2>
    <a href="/docs">接口自测（交互式文档）</a>
    <a href="/api/plans">行程列表（JSON）</a>
    <a href="/api/netinfo">网络自检</a>
    <a href="/api/regions">省市清单</a>
  </div>
</div></body></html>"""
    return HTMLResponse(html)


def _esc(text: str) -> str:
    """最小 HTML 转义：行程标题里出现过 & 和 <"""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@app.post("/api/interpret")
def post_interpret(body: dict = Body(...)):
    """
    一句话 → 结构化意图。这是 AI 站在"理解输入"这一头的地方。

      POST /api/interpret {"text":"想拍照、不想早起，别爬山"}
      → {"intent":"generate","preferences":{...},"source":{"preferences":"ai"}}

      POST /api/interpret {"text":"下午要下雨了"}
      → {"intent":"event","event":{"type":"rain",...},"source":{"event":"ai"}}

    source 如实告诉调用方这次是模型解析（ai）还是规则兜底（rule），
    界面应该显示出来 —— 不能把规则结果伪装成模型结果。
    """
    text = str(body.get("text") or "").strip()
    if not text:
        return _error("EMPTY_TEXT", "先说一句话，例如「想拍照、不想早起，别爬山」或「下午要下雨了」")

    # 意图判定用规则做，不用模型：这一步必须稳定可复现
    event_candidate, event_source = ai_parse_event(text)
    preferences, pref_source = ai_parse_preferences(text)

    intent = "event" if event_candidate and event_candidate.get("type") in ("rain", "delay", "cancel") else "generate"

    return _ok(
        {
            "intent": intent,
            "text": text,
            "preferences": preferences if intent == "generate" else None,
            "event": event_candidate if intent == "event" else None,
            "source": {"preferences": pref_source, "event": event_source},
            "aiAvailable": ai_available(),
            "note": (
                "模型解析" if (pref_source == "ai" or event_source == "ai")
                else "规则解析（未配 LLM_API_KEY 或模型调用失败），功能降级但可用"
            ),
        }
    )


@app.exception_handler(Exception)
def _global_error_handler(request: Request, exc: Exception):
    """兜底：任何没被处理的异常都不许变成 500 的 HTML。

    界面上要看到的是"为什么不行"，不是"服务器内部错误"。
    """
    detail = str(exc).strip() or type(exc).__name__
    return JSONResponse(
        status_code=200,
        content={"ok": False, "error": {"code": "SERVER_ERROR", "message": detail}},
    )


@app.post("/api/generate")
def post_generate(body: dict = Body(...)):
    """
    按偏好生成一份行程，并直接注册进计划表 —— 生成完就能发事件、求方案、应用、撤销。

    请求体（全部可选，缺省用默认值）：
      {"city":"杭州","startDate":"2026-11-19","days":2,"startTime":"09:30","endTime":"20:00",
       "interests":["景点","公园","博物馆"],"mustVisit":["清河坊历史文化特色街区"],
       "avoid":["爬山"],"pace":"normal","maxTransitMin":60,"startPlace":"",
       "lodging":"杭州东站","avoidWalking":true}

    日期也可以传 date / endDate；date 是 startDate 的兼容别名。
    lodging 是酒店名或区域；avoidWalking 表示“少走路”。

    也可以只给一句话，由 AI 解析成偏好：
      {"text":"想拍照、不想早起、别爬山"}

    为什么要注册进来：生成不是终点。用户看到行程后马上要能"下雨了怎么办"，
    所以生成的计划必须和内置计划享受同一套 /event、/repair、/apply、/undo。
    """
    _log_generate("request", body)
    interpretation = None
    text = str(body.get("text") or "").strip()
    if text:
        # AI 解析；显式给了的字段优先，其余由解析结果补
        parsed, source = ai_parse_preferences(text)
        for field, value in parsed.items():
            if field not in body or body.get(field) in (None, "", []):
                body[field] = value
        interpretation = {"text": text, "source": source}

    # 输入边界：先说清楚哪里不对，不要让它变成"生成失败"
    city_text = str(body.get("city") or "").strip()
    if not city_text:
        return _error("INVALID_INPUT", "先选一个目的地城市")
    trip_date_raw = str(body.get("startDate") or body.get("date") or "").strip()
    if trip_date_raw:
        try:
            datetime.strptime(trip_date_raw, "%Y-%m-%d")
        except ValueError:
            return _error("INVALID_INPUT", f"日期格式应为 2026-11-19 这样，收到「{trip_date_raw}」")
    for field, label in (("startTime", "出门时间"), ("endTime", "收工时间")):
        value = str(body.get(field) or "").strip()
        if value and not re.fullmatch(r"\d{1,2}:\d{2}", value):
            return _error("INVALID_INPUT", f"{label}格式应为 09:30 这样，收到「{value}」")

    try:
        trip_date = trip_date_raw or datetime.now().strftime("%Y-%m-%d")
        trip_days = int(body.get("days") or 1)
        end_text = str(body.get("endDate") or "").strip()
        if end_text:
            try:
                start_dt = datetime.strptime(trip_date, "%Y-%m-%d")
                end_dt = datetime.strptime(end_text, "%Y-%m-%d")
                trip_days = max(1, (end_dt - start_dt).days + 1)
                if trip_days > 14:
                    trip_days = 14
                    body["_daysCapped"] = True
            except ValueError:
                pass
        prefs = Preferences(
            city=str(body.get("city") or "杭州"),
            date=trip_date,
            start_time=str(body.get("startTime") or "09:30"),
            end_time=str(body.get("endTime") or "20:00"),
            interests=list(body.get("interests") or []),
            must_visit=list(body.get("mustVisit") or []),
            avoid=list(body.get("avoid") or []),
            pace=str(body.get("pace") or "normal"),
            max_transit_min=int(body.get("maxTransitMin") or 60),
            start_place=str(body.get("startPlace") or ""),
            start_lat=float(body.get("startLat") or 0.0),
            start_lng=float(body.get("startLng") or 0.0),
            budget_per_person=int(body.get("budgetPerPerson") or 0),
            # AI 可能把没提到的字段填成 null；null 要按“默认开启”处理，
            # 不能让 bool(None) 把用户默认的优先高评分悄悄关掉。
            prefer_high_rating=(
                True
                if body.get("preferHighRating") is None
                else bool(body.get("preferHighRating"))
            ),
            lodging=str(body.get("lodging") or "").strip(),
            avoid_walking=bool(body.get("avoidWalking") or False),
            days=trip_days,
        )
        raw_plan = generate(prefs)
    except Exception as exc:  # 没配 Key / 搜不到地点 / 网络失败，都给出可读原因
        _log_generate("error", body, exc)
        detail = str(exc).strip() or type(exc).__name__
        return _error("GENERATE_FAILED", detail)

    parsed = Plan.from_dict(raw_plan)

    # 每次生成给一个唯一 id：否则都叫 p_generated 会互相覆盖，
    # 首页"我的计划"里也就只有一条。
    stamp = datetime.now().strftime("%m%d-%H%M%S")
    parsed.plan_id = f"p_gen_{stamp}"
    parsed.version = 1
    persist(parsed)

    PLANS[parsed.plan_id] = parsed.clone()
    VERSIONS[parsed.plan_id] = [parsed.clone()]

    # 天数超上限被截断：明确说出来，别让用户以为排了 30 天
    if body.get("_daysCapped"):
        generation = raw_plan.setdefault("generation", {})
        generation.setdefault("warnings", []).append(
            "一次最多排 14 天，已按 14 天生成；更长的行程建议分两次排"
        )
        warnings = generation.get("warnings") or []
        if parsed.generation is not None:
            parsed.generation["warnings"] = list(warnings)

    return _ok(
        {
            "plan": parsed.to_dict(),
            "version": 1,
            "generation": raw_plan.get("generation", {}),
            # 这次偏好是怎么来的：模型解析还是规则解析，界面要如实显示
            "interpretation": interpretation,
            "hint": f"接下来可以 POST /api/plan/{parsed.plan_id}/event 试试下雨",
        }
    )


@app.post("/api/reset")
def reset():
    for _pid in list(PLANS.keys()):
        _orig = PLANS[_pid]
        # 用版本栈最底部那版做原始快照
        _base = VERSIONS[_pid][0].clone()
        PLANS[_pid] = _base.clone()
        VERSIONS[_pid] = [_base.clone()]
    return _ok({"reset": True, "plans": list(PLANS.keys())})


# App 用 UDP 广播找我们；IP 变了也不用改配置。
# 放在模块级，uvicorn 导入时就会启动，不依赖生命周期事件。
start_discovery()


@app.get("/api/plan/{plan_id}")
def get_plan(plan_id: str):
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    return _ok({"plan": plan.to_dict(), "version": plan.version})


def _member_of(plan_id: str, body: dict):
    """从请求体里取成员；没有就返回 (None, 错误响应)"""
    member_id = str(body.get("memberId") or "").strip()
    if not member_id:
        return None, _error("NO_MEMBER", "缺少 memberId：多人协作要先加入行程")
    member = COLLAB.member(plan_id, member_id)
    if member is None:
        return None, _error("NOT_JOINED", "你还没加入这次行程，请先调用 members 加入")
    return member, None


def _version_guard(plan, body: dict):
    """
    乐观锁：客户端带上它看到的版本号，对不上就拒绝，防止两人同改时悄悄覆盖。
    """
    expected = body.get("expectedVersion")
    if expected is None:
        return None
    try:
        expected = int(expected)
    except (TypeError, ValueError):
        return _error("BAD_VERSION", "expectedVersion 必须是整数")
    if expected != plan.version:
        return _error(
            "VERSION_CONFLICT",
            f"计划已被别人改到 v{plan.version}（你看到的是 v{expected}），请刷新后再操作",
            409,
        )
    return None


def _local_ipv4() -> list[dict[str, object]]:
    """本机所有非回环 IPv4（给 /api/netinfo 用）"""
    import socket as _socket

    found: list[dict[str, object]] = []
    try:
        hostname = _socket.gethostname()
        for info in _socket.getaddrinfo(hostname, None, _socket.AF_INET):
            address = info[4][0]
            if address.startswith("127.") or address.startswith("169.254."):
                continue
            if all(item["ip"] != address for item in found):
                found.append({"ip": address, "url": f"http://{address}:8000"})
    except Exception:
        pass
    return found


@app.get("/api/netinfo")
def get_netinfo():
    """自报家门：手机用浏览器打开这个接口，就能判断网络通不通。

    协议 -> 端口 -> 应用，一层层排除：
      · 浏览器都打不开  → 网络/防火墙/AP 隔离问题，跟 App 无关
      · 浏览器能打开 App 不行 → App 的地址配置问题
    """
    return _ok(
        {
            "app": "yingbian",
            "port": 8000,
            "discoveryPort": 8001,
            "addresses": _local_ipv4(),
            "hint": "手机浏览器打开任意一个 url + /api/plans，能看到 JSON 就说明网络是通的",
        }
    )


@app.get("/api/regions")
def get_regions(force: bool = Query(default=False)):
    """省 → 市两级清单，供新建行程时选目的地。

    数据来自高德行政区划接口，首次调用后缓存到 data/regions.json，
    之后秒回。取不到就返回空列表，界面退回手输城市，不编数据。
    """
    try:
        data = load_regions(force=force)
    except Exception as exc:
        return _error("REGIONS_FAILED", str(exc))
    return _ok(data)


@app.get("/api/plans")
def list_plans():
    """
    "我的计划"首页的数据源。按更新时间倒序，最近改过的排在最前面。

    builtin=true 的是仓库内置的示范计划（用来讲"零缓冲会全崩""有缓冲能吸收"），
    用户可以删掉自己生成的，内置的不建议删。
    """
    items = []
    for plan_id, plan in PLANS.items():
        path = PLAN_DIR / f"{plan_id}.json"
        stored = path.exists()
        items.append(
            {
                "planId": plan_id,
                "title": plan.title,
                "date": plan.date,
                "nodeCount": len([n for n in plan.nodes if not getattr(n, "dropped", False)]),
                "confirmedCount": len(plan.confirmed_nodes()),
                "version": plan.version,
                "updatedAt": (
                    datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %H:%M")
                    if stored
                    else ""
                ),
                "builtin": not stored,
            }
        )
    items.sort(key=lambda item: (item["updatedAt"], item["planId"]), reverse=True)
    return _ok({"plans": items})


@app.delete("/api/plans/{plan_id}")
def delete_plan(plan_id: str):
    if plan_id not in PLANS:
        return _error("NOT_FOUND", "计划不存在", 404)
    path = PLAN_DIR / f"{plan_id}.json"
    if path.exists():
        path.unlink()
    PLANS.pop(plan_id, None)
    VERSIONS.pop(plan_id, None)
    return _ok({"deleted": plan_id, "remaining": list(PLANS)})


@app.post("/api/plans")
def post_plans(body: dict = Body(...)):
    return _error("USE_GENERATE", "新建行程请用 POST /api/generate", 400)


@app.post("/api/plan/{plan_id}/members")
def post_member(plan_id: str, body: dict = Body(...)):
    """加入这次行程（可重复调用，幂等）"""
    if _plan_or_404(plan_id) is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    member_id = str(body.get("memberId") or "").strip()
    if not member_id:
        return _error("NO_MEMBER", "缺少 memberId")
    member = COLLAB.join(plan_id, member_id, str(body.get("name") or ""))
    return _ok({"member": member.to_dict(), "members": [m.to_dict() for m in COLLAB.roster(plan_id)]})


@app.get("/api/plan/{plan_id}/members")
def get_members(plan_id: str):
    return _ok({"members": [m.to_dict() for m in COLLAB.roster(plan_id)]})


@app.get("/api/plan/{plan_id}/activity")
def get_activity(plan_id: str):
    """谁在什么时候改了什么 —— 替代群聊刷屏"""
    return _ok({"activity": COLLAB.feed(plan_id)})


@app.post("/api/plan/{plan_id}/vote/start")
def post_vote_start(plan_id: str, body: dict = Body(...)):
    """
    发起投票。影响大的变化不该由"谁手快"决定，而是少数服从多数 + 超时兜底。
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    member, err = _member_of(plan_id, body)
    if err is not None:
        return err
    event = body.get("event") or {}
    round_ = COLLAB.start_vote(
        plan_id,
        event,
        ttl_sec=int(body.get("ttlSec") or 300),
        default_scheme=str(body.get("defaultScheme") or "B"),
        initiator=member,
    )
    return _ok(round_.to_dict())


@app.post("/api/plan/{plan_id}/vote")
def post_vote(plan_id: str, body: dict = Body(...)):
    """投一票"""
    if _plan_or_404(plan_id) is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    member_id = str(body.get("memberId") or "").strip()
    scheme = str(body.get("schemeId") or body.get("scheme") or "").upper()
    if scheme and scheme not in SCHEMES:
        return _error("BAD_SCHEME", f"只能投 {'/'.join(SCHEMES)}")
    round_, message = COLLAB.cast_vote(plan_id, member_id, scheme)
    if round_ is None:
        return _error("NO_VOTE", message)
    if message:
        return _error("VOTE_REJECTED", message, 409)
    return _ok(round_.to_dict())


@app.get("/api/plan/{plan_id}/vote")
def get_vote(plan_id: str):
    round_ = COLLAB.current_vote(plan_id)
    if round_ is None:
        return _ok({"vote": None})
    return _ok({"vote": round_.to_dict(), "members": [m.to_dict() for m in COLLAB.roster(plan_id)]})


@app.post("/api/plan/{plan_id}/event")
def post_event(plan_id: str, body: dict = Body(...)):
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    member_id = str(body.get("memberId") or "").strip()
    if member_id:
        member = COLLAB.member(plan_id, member_id)
        if member is not None:
            COLLAB.record(
                plan_id,
                member.id,
                member.name,
                f"{member.name} 提出变化：{_describe_event(body)}",
            )
    event = Event.from_dict(body)
    report = propagate(plan, event)
    return _ok(report.to_dict())


@app.get("/api/plan/{plan_id}/cursor")
def get_cursor(
    plan_id: str,
    lat: float = Query(...),
    lng: float = Query(...),
    now: str = Query(default=""),
    today: str = Query(default=""),
):
    """指针 + 围栏 + 停留：回答"这一站到底算不算到了"。

    只看当前站和下一站，进围栏不算到、停留够才算 ——
    这样商场里相隔几十米的两家店也不会误判。
    """
    from yingbian.cursor import tick as cursor_tick

    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    text = (now or "").strip()
    if text:
        try:
            now_minutes = parse_time(text)
        except Exception:
            return _error("BAD_TIME", "now 需要 HH:mm 格式")
    else:
        stamp = datetime.now()
        now_minutes = stamp.hour * 60 + stamp.minute
    day = today.strip() or datetime.now().strftime("%Y-%m-%d")
    try:
        result = cursor_tick(plan, plan_id, lat, lng, now_minutes, day)
    except Exception as exc:
        return _error("CURSOR_FAILED", str(exc))
    result["checkedAt"] = format_time(now_minutes)
    return _ok(result)


@app.post("/api/plan/{plan_id}/cursor/confirm")
def post_cursor_confirm(plan_id: str, body: dict = Body(...)):
    """确认到达：推进指针。"""
    from yingbian.cursor import confirm as cursor_confirm

    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    node_id = str(body.get("nodeId") or "").strip()
    if not node_id:
        return _error("BAD_REQUEST", "要给 nodeId")
    cursor_confirm(plan_id, node_id)
    return _ok({"confirmed": node_id})

@app.get("/api/plan/{plan_id}/patrol")
def get_patrol(
    plan_id: str,
    now: str = Query(default=""),
    lat: float | None = Query(default=None),
    lng: float | None = Query(default=None),
    arrived: str = Query(default=""),
    today: str = Query(default=""),
):
    """主动巡检：不等用户开口，先发现"该改计划了"。

    返回提醒清单（落后 / 天气 / 临近最晚进入 / 没有缓冲），
    每条都带 nodeId 和 severity，前端据此决定打扰力度。

    纯确定性判断，不调模型 —— 所以可以在 App 里每隔一段时间调一次。
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    text = (now or "").strip()
    if text:
        try:
            now_minutes = parse_time(text)
        except Exception:
            return _error("BAD_TIME", "now 需要 HH:mm 格式")
    else:
        stamp = datetime.now()
        now_minutes = stamp.hour * 60 + stamp.minute

    try:
        result = run_patrol(
        plan,
        now_minutes,
        lat,
        lng,
        arrived=[x for x in (arrived or "").split(",") if x.strip()],
        today=today or datetime.now().strftime("%Y-%m-%d"),
    )
    except Exception as exc:
        return _error("PATROL_FAILED", str(exc))
    return _ok(result)


@app.post("/api/plan/{plan_id}/locate")
def post_locate(plan_id: str, body: dict = Body(...)):
    """按当前位置 + 当前时间判断是否落后，落后就给改法。

    场景：17:00 本该到下一个点，人还在上一个点。
    位置只在这一刻用一次，不做持续定位、不留轨迹。

    请求：{lat, lng, now?: "HH:mm"}
      now 可选 —— 演示时可以传"假时间"，把"下午五点"这个场景演出来。
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    try:
        lat = float(body.get("lat"))
        lng = float(body.get("lng"))
    except (TypeError, ValueError):
        return _error("BAD_POSITION", "需要 lat 和 lng")

    now_text = str(body.get("now") or "").strip()
    if now_text:
        try:
            now_minutes = parse_time(now_text)
        except Exception:
            return _error("BAD_TIME", "now 需要 HH:mm 格式")
    else:
        stamp = datetime.now()
        now_minutes = stamp.hour * 60 + stamp.minute

    raw_skip = body.get("skipNodeIds")
    skip_ids: set[str] = set()
    if isinstance(raw_skip, (list, tuple)):
        skip_ids = {str(item) for item in raw_skip if str(item).strip()}

    try:
        result = location_locate(plan, lat, lng, now_minutes, skip_ids=skip_ids)
    except Exception as exc:
        return _error("LOCATE_FAILED", str(exc))

    member = COLLAB.member(plan_id, str(body.get("memberId") or "").strip())
    if member is not None and result.get("status") == "behind":
        COLLAB.record(
            plan_id, member.id, member.name,
            f"{member.name} 定位检查：落后 {result.get('driftMinutes')} 分钟（在「{result.get('atNodeTitle')}」）",
        )
    return _ok(result)


@app.post("/api/plan/{plan_id}/checkin")
def post_checkin(plan_id: str, body: dict = Body(...)):
    """到达打卡：准时只确认；晚到则返回影响和可执行方案。

    位置只作为用户主动打卡的上下文，不在这里做持续定位或轨迹共享。
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    try:
        minutes = int(body.get("minutes") or 0)
    except (TypeError, ValueError):
        return _error("BAD_MINUTES", "晚到分钟数必须是整数")
    if minutes < 0 or minutes > 180:
        return _error("BAD_MINUTES", "晚到分钟数应在 0–180 之间")

    node_id = str(body.get("nodeId") or "").strip() or None
    person_id = str(body.get("personId") or "").strip() or None
    try:
        result = location_checkin(plan, node_id, minutes, person_id)
    except ValueError as exc:
        return _error("BAD_CHECKIN", str(exc))

    member = COLLAB.member(plan_id, str(body.get("memberId") or "").strip())
    if member is not None:
        where = result.get("nodeTitle") or "行程"
        detail = "准时到达" if minutes == 0 else f"晚到 {minutes} 分钟"
        COLLAB.record(plan_id, member.id, member.name, f"{member.name} 在「{where}」打卡：{detail}")
    return _ok(result)


def _describe_event(body: dict) -> str:
    kind = str(body.get("type") or "")
    if kind == "rain":
        return f"{body.get('from', '?')}–{body.get('to', '?')} 降雨"
    if kind == "delay":
        return f"{body.get('nodeId', '')} 延后 {body.get('minutes', 0)} 分钟"
    if kind == "cancel":
        return f"{body.get('nodeId', '')} 取消"
    return kind or "未知变化"


def _repair_signature(result: RepairResult) -> tuple:
    """用最终计划判断两套方案是否真的相同，而不是只比方案名字。"""
    return (
        result.status,
        tuple(
            (node.id, node.title, node.start, node.end, node.dropped, node.place, node.indoor)
            for node in result.plan.nodes
        ),
    )


def _dedupe_repairs(results: list[RepairResult]) -> list[RepairResult]:
    if len(results) < 2:
        return results
    unique: list[RepairResult] = []
    seen: dict[tuple, RepairResult] = {}
    for result in results:
        signature = _repair_signature(result)
        first = seen.get(signature)
        if first is None:
            seen[signature] = result
            unique.append(result)
        else:
            first.label = "两种偏好结果一致"
    return unique


def _select_repairs(results: list[RepairResult]) -> tuple[list[RepairResult], RepairResult | None]:
    """只把 blocked 当成阻断；如果还有可用方案，就不要把它一起藏掉。"""
    usable = [item for item in results if item.status != "blocked"]
    if usable:
        return _dedupe_repairs(usable), None
    blocked = next((item for item in results if item.status == "blocked"), None)
    return [], blocked


@app.post("/api/plan/{plan_id}/repair")
def post_repair(plan_id: str, body: dict = Body(...)):
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    raw_event = body.get("event") or body
    event = Event.from_dict(raw_event)
    schemes = body.get("schemes") or ["A", "B"]
    results = [repair(plan, event, key) for key in schemes]
    usable, blocked = _select_repairs(results)
    if not usable and blocked is not None:
        return _ok({
            "status": "blocked",
            "schemes": [],
            "blockedNode": blocked.blocked_node,
            "message": blocked.message,
        })
    return _ok({
        "status": "ok",
        "schemes": [item.to_dict() for item in usable],
        "blockedNode": None,
        "message": "",
    })


@app.post("/api/plan/{plan_id}/refine")
def post_refine(plan_id: str, body: dict = Body(...)):
    """按用户的一句意见改当前方案。

    请求：{text: "想把博物馆去掉，加上南阳府衙", city?: "南阳市", memberId?}
    返回：{plan, applied: [...], unsupported: "...", warnings: [...]}
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    text = str(body.get("text") or "").strip()
    if not text:
        return _error("EMPTY_TEXT", "先说要改什么，例如「想加个博物馆」「不想去咖啡馆」")

    city = str(body.get("city") or "").strip()
    if not city:
        city = str((plan.title or "").split(" ")[-1] or "").strip()

    parse_source = "rule"
    try:
        prefs, parse_source = ai_parse_preferences(text)
    except Exception as exc:
        return _error("REFINE_PARSE_FAILED", str(exc))

    must_visit = [w for w in (prefs.get("mustVisit") or []) if str(w).strip()]
    avoid = [w for w in (prefs.get("avoid") or []) if str(w).strip()]

    # 否定词守卫："不想去咖啡馆"常被模型解析成必去，这里用确定性规则纠正。
    # 宁可多删一项，也不要因为一句否定反而多塞一个点。
    negation = any(w in text for w in ("不想", "不要", "别", "去掉", "删掉", "换个", "不去"))
    if negation:
        moved = [w for w in must_visit if w]
        avoid = list(dict.fromkeys(avoid + moved))
        must_visit = []

    applied: list[str] = []
    warnings: list[str] = []
    working = plan

    # 1) 不想要的：按标题关键词删掉
    for word in avoid[:4]:
        stems = [word, word.rstrip("馆店厅室")]
        for node in list(working.nodes):
            if node.dropped or node.overnight:
                continue
            if any(stem and stem in (node.title or "") for stem in stems):
                try:
                    result = plan_remove_node(working, node.id)
                    working = result["plan"]
                    applied.append(f"删掉「{node.title}」")
                except Exception as exc:
                    warnings.append(str(exc))

    # 2) 想加的：按名字检索后插入（最多 2 个，避免一句话塞爆一天）
    for name in must_visit[:2]:
        try:
            result = plan_add_node(working, name, city, after_node_id=None, stay_min=60)
            working = result["plan"]
            applied.append(f"加上「{name}」")
            warnings.extend(result.get("warnings") or [])
        except Exception as exc:
            warnings.append(f"「{name}」没加上：{exc}")

    unsupported = ""
    if not applied:
        unsupported = (
            "这句我还没法可靠地改到方案上。可以试试更具体的说法，"
            "比如「加上南阳府衙」「不想去咖啡馆」"
        )

    if applied:
        _commit_plan(plan_id, working, body, "按意见调整：" + "、".join(applied[:3]))

    return _ok(
        {
            "plan": PLANS[plan_id].to_dict() if applied else plan.to_dict(),
            "applied": applied,
            "unsupported": unsupported,
            "warnings": warnings,
            "parseSource": parse_source,
        }
    )


@app.get("/api/places")
def get_places(
    keyword: str = Query(default=""),
    lat: float | None = Query(default=None),
    lng: float | None = Query(default=None),
    city: str = Query(default=""),
    limit: int = Query(default=8),
):
    """按关键词给候选，并按离你最近排序：让用户点一个，而不是猜为什么搜不到。"""
    from yingbian.poi import clean_place_name, distance_m, search_candidates

    text = clean_place_name(keyword)
    if not text:
        return _error("EMPTY_KEYWORD", "先输入店名或地名")
    try:
        found = search_candidates(city, text, limit=max(limit, 10))
    except Exception as exc:
        return _error("SEARCH_FAILED", str(exc))

    items = []
    for poi in found:
        dist = None
        if lat is not None and lng is not None:
            try:
                from types import SimpleNamespace

                dist = int(
                    distance_m(
                        SimpleNamespace(lat=lat, lng=lng), poi
                    )
                )
            except Exception:
                dist = None
        items.append(
            {
                "name": poi.name,
                "address": poi.address or "",
                "category": poi.category,
                "distanceM": dist,
            }
        )
    items.sort(key=lambda x: (x["distanceM"] is None, x["distanceM"] or 0))
    return _ok({"keyword": text, "places": items[:limit]})

@app.post("/api/plan/{plan_id}/nodes")
def post_add_node(plan_id: str, body: dict = Body(...)):
    """在某一站之后加一站。

    用户看着行程说"这里我想加一站"，系统按真实通勤把这一站塞进依赖图，
    后面的点按差额整体顺延 —— 不是让他回去改提示词重来。

    请求：{title, afterNodeId?, stayMin?, city?, memberId?, expectedVersion?}
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    conflict = _version_guard(plan, body)
    if conflict is not None:
        return conflict

    city = str(body.get("city") or "").strip()
    if not city:
        # 没给城市就用行程标题里的城市名猜一下；猜不到就报错，别用默认城市
        city = str((plan.title or "").split(" ")[-1] or "").strip()
    try:
        result = plan_add_node(
            plan,
            title=str(body.get("title") or ""),
            city=city,
            after_node_id=(str(body.get("afterNodeId") or "").strip() or None),
            stay_min=int(body.get("stayMin") or 60),
        )
    except Exception as exc:
        message = str(exc)
        # 搜不到时把高德候选给出，"没搜到"本身不是可操作的信息
        if "没搜到" in message or "搜不到" in message:
            try:
                options = [
                    {"name": p.name, "address": p.address or "", "category": p.category}
                    for p in search_candidates(city, str(body.get("title") or ""), limit=5)
                ]
            except Exception:
                options = []
            print(f"[poi] 加站搜不到 city={city!r} keyword={body.get('title')!r} 候选={len(options)}")
            if options:
                return JSONResponse(
                    status_code=200,
                    content={
                        "ok": False,
                        "error": {
                            "code": "PLACE_NOT_FOUND",
                            "message": f"没直接搜到「{body.get('title')}」，这几个是接近的，点一个试试",
                            "candidates": options,
                        },
                    },
                )
        return _error("ADD_NODE_FAILED", message)

    new_plan = result["plan"]
    _commit_plan(plan_id, new_plan, body, f"加了一站「{body.get('title')}」")
    return _ok(
        {
            "plan": PLANS[plan_id].to_dict(),
            "nodeId": result["nodeId"],
            "version": PLANS[plan_id].version,
            "warnings": result.get("warnings") or [],
        }
    )


@app.delete("/api/plan/{plan_id}/nodes/{node_id}")
def delete_node(plan_id: str, node_id: str, expectedVersion: int | None = Query(default=None)):
    """删掉一站，前后两站重新连起来并重算通勤。"""
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    if expectedVersion is not None and expectedVersion != plan.version:
        return JSONResponse(
            status_code=409,
            content={
                "ok": False,
                "error": {
                    "code": "VERSION_CONFLICT",
                    "message": f"这份计划已被改过（当前 v{plan.version}），先刷新再删",
                },
            },
        )
    try:
        result = plan_remove_node(plan, node_id)
    except Exception as exc:
        return _error("REMOVE_NODE_FAILED", str(exc))

    new_plan = result["plan"]
    _commit_plan(plan_id, new_plan, {}, f"删掉了「{result.get('removed')}」")
    return _ok(
        {
            "plan": PLANS[plan_id].to_dict(),
            "removed": result.get("removed"),
            "version": PLANS[plan_id].version,
            "warnings": result.get("warnings") or [],
        }
    )


@app.post("/api/plan/{plan_id}/apply")
def post_apply(plan_id: str, body: dict = Body(...)):
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    # 多人同时改时，宁可让后到的那个人刷新一次，也不要悄悄覆盖别人的改动
    conflict = _version_guard(plan, body)
    if conflict is not None:
        return conflict

    actions = body.get("actions") or []
    new_plan = apply_actions(plan, actions)
    new_plan.version = len(VERSIONS[plan_id]) + 1
    PLANS[plan_id] = new_plan
    VERSIONS[plan_id].append(new_plan.clone())
    # 用户自己生成的计划要落盘，首页的"更新时间"才准
    if (PLAN_DIR / f"{plan_id}.json").exists():
        persist(new_plan)

    member = COLLAB.member(plan_id, str(body.get("memberId") or "").strip())
    if member is not None:
        COLLAB.record(
            plan_id,
            member.id,
            member.name,
            f"{member.name} 应用了方案（v{new_plan.version}，改了 {len(actions)} 处）",
        )
    return _ok({"plan": new_plan.to_dict(), "version": new_plan.version})


def _refresh_generation_warnings(plan: Plan) -> None:
    """按当前节点重算"数量型"警告。

    生成时的结论只对生成那一刻成立：用户加了站、删了站、定了住宿之后，
    「只排到 1 个地点」「住宿未指定」这类话就可能变成错的。
    与其让提示和行程打架，不如每次改动后按现状重写。
    """
    generation = getattr(plan, "generation", None)
    if not isinstance(generation, dict):
        return
    warnings = [str(w) for w in (generation.get("warnings") or [])]
    # 集合/出发节点也带坐标（用来判断到站），但它不是"景点"，
    # 不能算进"排到几个地点"里。
    stops = [
        n
        for n in plan.nodes
        if n.poi and not n.overnight and not n.id.endswith("_meet")
    ]
    stop_count = len(stops)

    # 数量型：只留仍然成立的
    warnings = [w for w in warnings if not w.startswith("这次只排到")]
    if stop_count < 3:
        warnings.append(
            f"这次只排到 {stop_count} 个地点：起点较远或时间太短。"
            "计划仍然保留，不会因为点少而加载失败；可以晚点出发、放宽通勤或减少必去点"
        )

    # 住宿：现在有住宿了，就别再提"未指定"
    has_lodging = any(
        n.overnight and (n.place or "").strip() for n in plan.nodes
    )
    if has_lodging:
        warnings = [w for w in warnings if not w.startswith("住宿未指定")]

    generation["warnings"] = warnings
    try:
        plan.generation = generation
    except Exception:
        pass


def _commit_plan(plan_id: str, new_plan: Plan, body: dict, activity: str) -> None:
    """保存一次用户可见的改动：版本栈 + 内存 + 落盘 + 协作记录。"""
    # 先按当前节点重算"数量型"警告，别让旧结论挂在全新的行程上
    _refresh_generation_warnings(new_plan)
    new_plan.version = len(VERSIONS[plan_id]) + 1
    PLANS[plan_id] = new_plan
    VERSIONS[plan_id].append(new_plan.clone())
    if (PLAN_DIR / f"{plan_id}.json").exists():
        persist(new_plan)
    member = COLLAB.member(plan_id, str(body.get("memberId") or "").strip())
    if member is not None:
        COLLAB.record(plan_id, member.id, member.name, f"{member.name} {activity}")


def _open_close(node) -> tuple[int, int] | None:
    """从节点的高德营业时间里取 (开门, 关门)，解析不了返回 None。"""
    raw = str((node.poi or {}).get("openTime") or "")
    if "-" not in raw:
        return None
    left, _, right = raw.partition("-")
    open_min, close_min = parse_time(left), parse_time(right)
    if open_min is None or close_min is None or close_min <= open_min:
        return None
    return open_min, close_min


@app.post("/api/plan/{plan_id}/node/{node_id}/stay")
def post_node_stay(plan_id: str, node_id: str, body: dict = Body(...)):
    """调整一个地点的开始时间和/或停留时长，并把同一天后面的站点整体顺延。

    开始时间就是时间链上的那个时间点，用户最有资格改。这里不做“重新生成整份计划”，
    只改这一站和它后面的时间，避免用户改一个时间把其他地点都换掉。
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    conflict = _version_guard(plan, body)
    if conflict is not None:
        return conflict
    node = plan.find(node_id)
    if node is None:
        return _error("NOT_FOUND", "节点不存在", 404)
    # 过夜占位的时间由行程推出，不能单改。
    if node.overnight:
        return _error("BAD_NODE", "住宿节点的时间由行程推出，改前面那站即可")
    # 集合点/交通段没有"游玩时长"，但**可以改开始时间**（比如推迟出发）。
    is_poi = bool(node.poi) and node.type in {"place", "reservation"}
    wants_minutes = body.get("minutes") not in (None, "")
    if not is_poi and wants_minutes:
        return _error("BAD_NODE", "这一站没有停留时长，只能改开始时间")
    try:
        minutes = int(body.get("minutes", node.duration))
    except (TypeError, ValueError):
        return _error("BAD_MINUTES", "停留时长必须是整数分钟")
    minutes = max(15, min(480, minutes))
    start_raw = str(body.get("start") or "").strip()
    try:
        new_start = parse_time(start_raw) if start_raw else node.start
    except PlanError:
        return _error("BAD_START", "开始时间要写成 HH:mm，比如 09:30")
    if new_start is None:
        return _error("BAD_START", "开始时间要写成 HH:mm，比如 09:30")
    if not start_raw and minutes == node.duration:
        return _ok({"plan": plan.to_dict(), "version": plan.version, "changed": False})

    new_end = new_start + minutes
    if new_end > 24 * 60:
        return _error("BAD_START", "这一站会超过当天 24:00，请把开始时间提前一点")

    # 只能排到上一站结束 + 通勤之后，不能让时间链倒挂。
    if start_raw:
        day = sorted(
            (
                item
                for item in plan.nodes
                if not item.dropped and (item.date or plan.date) == (node.date or plan.date)
            ),
            key=lambda item: (item.start, item.end),
        )
        index = day.index(node) if node in day else -1
        if index > 0:
            previous = day[index - 1]
            edge = next(
                (
                    item
                    for item in plan.edges
                    if item.src == previous.id and item.dst == node.id
                ),
                None,
            )
            gap = edge.min_gap if edge is not None else 0
            earliest = previous.end + gap
            if new_start < earliest:
                return _error(
                    "TOO_EARLY",
                    f"最早只能从 {format_time(earliest)} 开始：上一站 {format_time(previous.end)} 结束"
                    + (f"，路上还要 {gap} 分钟" if gap else ""),
                )

    window = _open_close(node)
    if window is not None and new_end > window[1]:
        return _error(
            "CLOSED",
            f"按高德营业时间 {window[0] // 60:02d}:{window[0] % 60:02d}–"
            f"{window[1] // 60:02d}:{window[1] % 60:02d}，停留 {minutes} 分钟会超过打烊时间",
        )

    working = plan.clone()
    target = working.find(node_id)
    old_duration = target.duration
    old_start = target.start
    old_end = target.end
    delta = new_end - old_end
    target.start = new_start
    target.end = new_end
    if window is not None:
        target.window_latest = window[1] - minutes
    target.stay_basis = "用户调整"
    if target.poi:
        target.poi["stayMin"] = minutes
        target.poi["stayBasis"] = "用户调整"

    # 只顺延同一天、原本在这一站结束之后的节点；前面的不动。
    for other in working.nodes:
        if other.id == target.id or other.dropped:
            continue
        if (other.date or working.date) != (target.date or working.date):
            continue
        if other.start < old_end:
            continue
        other.start += delta
        other.end += delta
        if other.window_latest is not None:
            other.window_latest += delta

    changes: list[str] = []
    if new_start != old_start:
        changes.append(f"开始改为 {format_time(new_start)}")
    if minutes != old_duration:
        changes.append(f"停留改为 {minutes} 分钟")
    activity = f"把「{target.title}」" + "、".join(changes or ["时间"])
    if delta:
        activity += f"（当天后续顺延 {delta:+d} 分钟）"
    _commit_plan(
        plan_id,
        working,
        body,
        activity,
    )
    return _ok({"plan": working.to_dict(), "version": working.version, "changed": True})


@app.post("/api/plan/{plan_id}/lodging")
def post_lodging(plan_id: str, body: dict = Body(...)):
    """生成后再填/改住宿：只改酒店节点和紧邻的两段通勤，不动白天行程。"""
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    conflict = _version_guard(plan, body)
    if conflict is not None:
        return conflict
    name = str(body.get("lodging") or "").strip()
    if not name:
        return _error("BAD_LODGING", "请填写酒店名或附近地标")
    city = str((plan.generation or {}).get("city") or "").strip()
    if not city:
        return _error("NO_CITY", "这份计划没有记录城市，无法按酒店重排；请重新生成")
    poi = find_by_name(city, name)
    if poi is None:
        return _error("NOT_FOUND", f"在「{city}」没搜到住宿「{name}」，换个酒店名或附近地标试试")

    working = plan.clone()
    hotels = [n for n in working.nodes if n.overnight]
    if not hotels:
        return _error("NO_HOTEL_NODE", "这是一日行程，没有住宿节点")

    target_id = str(body.get("nodeId") or "").strip()
    if target_id:
        targets = [n for n in hotels if n.id == target_id]
        if not targets:
            return _error("NOT_FOUND", "这一晚的住宿节点不存在", 404)
    else:
        targets = hotels

    edited_night = ""
    for hotel in targets:
        night = hotel.title.split("第 ")[-1].split(" 晚")[0] if "第 " in hotel.title else ""
        if night:
            edited_night = night
        hotel.title = f"{poi.name} · 住宿" + (f"（第 {night} 晚）" if night else "")
        hotel.place = poi.name
        hotel.confidence = poi.data_quality()
        hotel.poi = {
            "name": poi.name,
            "address": poi.address,
            "rating": poi.rating or None,
            "cost": poi.cost or None,
            "openTime": poi.open_time or None,
        }
        hotel.source.note = "用户指定住宿，已作为第二天的出发点"

        # 只重算“最后一站 → 酒店”这一段的真实通勤与到店时间。
        edge = next(
            (e for e in working.edges if e.dst == hotel.id and e.type in {"precedes", "requires"}),
            None,
        )
        if edge is not None:
            previous = working.find(edge.src)
            if previous is not None:
                prev_data = getattr(previous, "poi", None) or {}
                if prev_data.get("lat") and prev_data.get("lng"):
                    prev_poi = Poi(
                        id=str(prev_data.get("id") or previous.id),
                        name=str(prev_data.get("name") or previous.title),
                        category="other",
                        indoor=False,
                        lng=float(prev_data["lng"]),
                        lat=float(prev_data["lat"]),
                        stay_min=0,
                        address=str(prev_data.get("address") or ""),
                    )
                    route = choose_route(prev_poi, poi, city, avoid_walking=bool(
                        (working.generation or {}).get("avoidWalking")
                    ))
                    edge.transport = route
                    edge.min_gap = int(route.get("durationMin") or edge.min_gap or 0)
                    hotel.start = min(previous.end + edge.min_gap, 23 * 60 + 58)
                    hotel.end = 23 * 60 + 59

        # 只改这一晚之后的那个“出发”节点，不能把所有晚上都改成同一家。
        day_text = hotel.id.split("_")[0].lstrip("d")
        if day_text.isdigit():
            next_day = int(day_text) + 1
            meet = working.find(f"d{next_day}_meet")
            if meet is not None:
                meet.title = f"{poi.name}出发（第 {next_day} 天）"
                meet.place = poi.name
                meet.source.note = "从昨晚的住宿出发"

    working.generation = dict(working.generation or {})
    working.generation["lodging"] = {
        "requested": name,
        "resolved": True,
        "name": poi.name,
        "place": poi.address,
    }
    label = f"把第 {edited_night} 晚住宿改为「{poi.name}」" if edited_night else f"把住宿改为「{poi.name}」"
    _commit_plan(plan_id, working, body, label)
    return _ok({"plan": working.to_dict(), "version": working.version})


@app.post("/api/plan/{plan_id}/undo")
def post_undo(plan_id: str):
    versions = VERSIONS.get(plan_id)
    if not versions:
        return _error("NOT_FOUND", "计划不存在", 404)
    if len(versions) <= 1:
        return _ok({"plan": versions[0].to_dict(), "version": versions[0].version})
    versions.pop()
    plan = versions[-1].clone()
    plan.version = len(versions)
    PLANS[plan_id] = plan
    return _ok({"plan": plan.to_dict(), "version": plan.version})


@app.get("/api/plan/{plan_id}/undo/preview")
def get_undo_preview(plan_id: str):
    """撤销前先告诉用户会退回什么，而不是点一下就悄悄变了。"""
    versions = VERSIONS.get(plan_id)
    if not versions:
        return _error("NOT_FOUND", "计划不存在", 404)
    if len(versions) <= 1:
        return _ok({
            "canUndo": False,
            "currentVersion": versions[0].version,
            "targetVersion": versions[0].version,
            "summary": "已经是这份计划最早的一版，没有可撤销的改动",
            "changes": [],
        })

    current = versions[-1]
    target = versions[-2]
    changes: list[dict[str, str]] = []
    for node in current.nodes:
        old = target.find(node.id)
        if old is None:
            changes.append({"nodeId": node.id, "title": node.title, "text": "这一站会被加回计划"})
            continue
        if node.start != old.start or node.end != old.end:
            changes.append({
                "nodeId": node.id,
                "title": old.title,
                "text": f"时间 {format_time(node.start)}–{format_time(node.end)} → "
                        f"{format_time(old.start)}–{format_time(old.end)}",
                "at": old.date or target.date,
            })
        elif node.title != old.title or node.place != old.place:
            changes.append({
                "nodeId": node.id,
                "title": node.title,
                "text": f"「{node.title}」→「{old.title or old.place}」",
                "at": old.date or target.date,
            })
    for node in target.nodes:
        if current.find(node.id) is None and not node.dropped:
            changes.append({"nodeId": node.id, "title": node.title, "text": "这一站会被恢复"})

    summary = (
        f"从 v{current.version} 退回 v{target.version}："
        + (f"{len(changes)} 处会恢复" if changes else "计划内容不变，只回退版本记录")
    )
    return _ok({
        "canUndo": True,
        "currentVersion": current.version,
        "targetVersion": target.version,
        "summary": summary,
        "changes": changes[:12],
        "changeCount": len(changes),
    })


@app.get("/api/plan/{plan_id}/weather")
def get_plan_weather(plan_id: str):
    """
    按"这份行程实际在哪"查天气。

    取消默认地点的原因：写死一个杭州坐标，会让宁波的行程显示杭州天气 ——
    数据是真的，但和用户无关，比没有更糟。
    找不到坐标就明确返回 available=false，界面不展示天气。
    """
    plan = _plan_or_404(plan_id)
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)

    point = None
    for node in plan.nodes:
        if getattr(node, "dropped", False):
            continue
        poi = getattr(node, "poi", None) or {}
        if poi.get("lat") and poi.get("lng"):
            point = poi
            break

    if point is None:
        return _ok(
            {
                "available": False,
                "reason": "这份行程没有地点坐标（内置示范计划），所以不给天气 —— 不拿默认城市冒充",
                "planId": plan_id,
            }
        )

    data = fetch_weather(point["lat"], point["lng"])
    data["available"] = True
    data["place"] = point.get("name") or ""
    data["planId"] = plan_id
    return _ok(data)


@app.get("/api/weather")
def get_weather(lat: float | None = Query(default=None), lng: float | None = Query(default=None)):
    return _ok(fetch_weather(lat, lng))


@app.post("/api/debug/lock")
def debug_lock(body: dict = Body(...)):
    """Demo-only helper for T4: lock a node before triggering rain."""
    plan = _plan_or_404(body.get("planId", BASE.plan_id))
    if plan is None:
        return _error("NOT_FOUND", "计划不存在", 404)
    node = plan.find(body.get("nodeId", ""))
    if node is None:
        return _error("NOT_FOUND", "节点不存在", 404)
    node.confirmed = bool(body.get("confirmed", True))
    return _ok({"plan": plan.to_dict(), "version": plan.version})


def _lan_ip() -> str:
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("8.8.8.8", 80))
        ip = probe.getsockname()[0]
        probe.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main() -> None:
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0")
    print("")
    print("=" * 52)
    print("应变 · 接口服务已启动")
    print("=" * 52)
    print(f"本机：    http://127.0.0.1:{port}")
    print(f"自测页：  http://127.0.0.1:{port}/")
    print(f"局域网：  http://{_lan_ip()}:{port}   <- 手机用这个")
    print(f"计划 ID： {BASE.plan_id}")
    print(
        "天气：    "
        + ("已配置 QWEATHER_KEY，使用真实数据" if os.environ.get("QWEATHER_KEY") else "未配置 Key，返回演示数据（会明确标注）")
    )
    print("按 Ctrl+C 停止")
    print("=" * 52)
    print("")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
