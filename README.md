# 应变 · W1 算法 + W2 接口 / Android 客户端

按 `W1施工图` 实现的 schema、四态传播、`shift/replace/trim/drop` 修复，加上 `W2施工图` 的 6 个接口，
以及“到达打卡 → 晚到影响 → 用户确认后改行程”的位置感知链路。
天气已接和风（`QWEATHER_KEY`，没配就返回明确标注的演示数据）。
Android 端在 `android/`，分 emulator（离线 mock）和 lan（连后端）两个包；
地址可在 App 的「连接设置」里改并测试连接，不用为换 IP 重新打包。

**产品介绍书（所有规则、阈值、判断条件）**：[`docs/产品介绍书.md`](docs/产品介绍书.md)

**在自己电脑上跑起来（队友必读）**：[`docs/队友-本机部署.md`](docs/队友-本机部署.md)
——分三种情况（只测 App / 自己跑后端 / 两台电脑都在用），含 6 类常见故障对照表。

**唯一数据源是 `data/plan-saturday.json`**；`archive/w2-reference/` 是组员的独立参考实现，
数据与主实现不同，不参与构建、测试和演示，详见 `archive/README.md`。

## 30 秒跑起来

不会敲命令：直接双击根目录的 `check-W1.bat`，它会跑完全部单元测试和 7 项接口巡检，
最后一行显示「7/7 项通过」就是 W1 验收 OK。

```powershell
python -m pip install -r requirements.txt
python -m yingbian check
python -m yingbian case T1 --repair --scheme B
```

## 黑屏 / 锁屏时保持后端运行

先说结论：**黑屏、锁屏本身不会停后端；真正会停的是电脑“睡眠 / 休眠”。**

1. 用「后台启动后端.bat」启动（不是「启动后端.bat」）。
   服务在后台跑，那个窗口会自己关掉；黑屏、锁屏、关窗口都不影响。
   日志：`logs\backend.out.log`、`logs\backend.err.log`；进程号：`logs\backend.pid`。
2. 要停就双击「停止后端.bat」。
3. 电源设置（只做一次）：设置 → 系统 → 电源和电池 → 屏幕和睡眠
   - 睡眠：接电源时改成「从不」
   - 笔记本「合上盖子时」：不采取任何操作

   ```powershell
   powercfg /change standby-timeout-ac 0
   powercfg /change hibernate-timeout-ac 0
   ```
4. 几个注意点
   - 电池模式下仍会在 1 小时后睡眠（省电）；要长时间跑就插着电。
   - 换 Wi-Fi / 热点后局域网 IP 会变，App 里要重填地址或点「自动寻找服务器」。
   - 判断服务是否还活着：`netstat -ano | findstr :8000`，有 `LISTENING` 就是在跑。
## W1 怎么验收

W1 是服务端的算法，没有自己的界面。验收分两层：

| 层 | 看什么 | 命令 / 入口 |
|---|---|---|
| 规则层 | T1–T4 四个用例的期望状态、方案动作、保留率 | `python -m yingbian case T1 --repair --scheme B` |
| 接口层 | 6 个接口串起来能否读计划→算影响→出方案→应用→撤销 | `python scripts\acceptance_w1.py --serve` |
| 界面层 | 手机上看得见的影响面板、方案对比、通知、待办 | `android/` 安装后点「模拟下雨」 |

接口巡检会自己起一个临时服务（默认 8011 端口），跑完自动关闭，不需要另开窗口；
也可以先 `python -m uvicorn server.app:app --port 8000`，再
`python scripts\acceptance_w1.py --base http://127.0.0.1:8000` 对着常驻服务跑。

## 四个验收用例

```powershell
python -m yingbian case T1
python -m yingbian case T2
python -m yingbian case T3
python -m yingbian case T4
python -m yingbian case T1 --repair --scheme B
```

| 用例 | 输入 | 期望 | 当前结果 |
|---|---|---|---|
| T1 | 降雨 15:00–17:00，概率 70% | 2/12，局部修复，改 2 处，保留率 100% | ✅ |
| T2 | 集合点延后 60 分钟 | 12/12，`blocked` 在集合点 | ✅ |
| T3 | 取消午餐 | 1/12，只改 1 处（换江畔小厨） | ✅ |
| T4 | 锁定日落点 + 降雨 | 日落点 `conflict`，`blocked` | ✅ |

```powershell
python -m unittest discover -s tests -v
```

当前 114 个测试：schema、T1–T4、接口、首页计划、两套方案、位置打卡、天气降级、
多日住宿锚点、多方式交通（步行/骑行/公交/打车）、少走路约束、自测页与重置。

## Android 客户端

`android/` 是 Compose 单 Activity 客户端，已实现 W2 的 S1–S5：
行程首页、计划图、两套方案对比、影响面板、通知预览、待办清单，以及空/加载/失败/阻断/离线状态。

```powershell
cd android
.\make-apks.ps1
# 产物：dist/yingbian-emulator.apk（离线演示）、dist/yingbian-lan.apk（真机联调）
```

`make-apks.ps1` 打包时会把本机局域网 IP 写进 LAN 包的默认地址；详细打开方式、设置页用法和演示路径见 `android/README.md`。

## 数据模型

`data/plan-saturday.json` 严格按 W1 §1：

```jsonc
{
  "planId": "p_sat_guzhen",
  "title": "周六古镇一日游",
  "date": "2026-11-14",
  "nodes": [{ "id": "n_sunset", "type": "place", "title": "湖边日落点",
    "start": "15:30", "end": "16:40", "indoor": false, "confirmed": false,
    "windowLatest": "16:00", "confidence": "high",
    "alternatives": [{ "id": "a_museum", "title": "市美术馆", "indoor": true,
      "start": "15:30", "end": "16:40", "travelMin": 20, "sacrifice": "看不到日落" }],
    "source": { "kind": "consensus", "note": "3 篇攻略推荐", "at": "2026-11-13" } }],
  "edges": [{ "from": "n_river", "to": "n_sunset", "type": "precedes", "minGapMin": 30 }]
}
```

约定：时间只写 `HH:mm`；`confirmed` 就是锁定；备选写在节点里；缓冲 = 实际间隙 − `minGapMin`。

## 四态与传播

| 状态 | 含义 | 系统动作 |
|---|---|---|
| `ok` | 正常 | — |
| `at_risk` | 受影响，能改 | 自动修复 |
| `invalid` | 失效，必须改 | 自动修复 |
| `conflict` | 锁定节点被影响 | 停下问用户 |

`yingbian/propagate.py` 的规则：

1. `rain`：室外 + 时间重叠 + 概率 ≥0.3 → `at_risk`。
2. `cancel` / `closed` → `invalid`。
3. `delay` → 该节点 `shift = minutes`。
4. 下游后移：`needed = max(0, 上游结束 + 上游 shift + minGapMin − 下游开始)`。
5. `新开始 > windowLatest` → `invalid`。
6. `confirmed` 收到 `at_risk` → `conflict`；已经 `invalid` 的保持 `invalid`。
7. `ratio`：≤30% 局部、30–60% 投票、>60% 全体。

## 修复

不是 CP-SAT，是 W1 §3 的规则修复，保证动作可解释、可复现：

```text
先扫 conflict → 有就 blocked，不修
按时间顺序处理非 ok 节点：
  shift   = 后移分钟 × w_shift
  replace = w_replace + travelMin × 0.5
  drop    = w_drop
  候选先试跑：会制造新 conflict 的直接淘汰
  剩下的选最小代价，改完立刻重跑 propagate
```

所有阈值和权重都在 `yingbian/rules.py`，改参数不用翻算法。

| 方案 | shift | replace | drop | 性格 |
|---|---|---|---|---|
| A 保时间 | 0.2 | 300 | 1500 | 能挪就挪，绝不换点、不删点 |
| B 保体验 | 4 | 50 | 1200 | 有备选就换；没备选宁可挪也不删 |

如果 A/B 最终计划完全一致，`/repair` 只返回一张卡片，标为「两种偏好结果一致」；
如果其中一套被锁定节点阻断、另一套仍可用，只返回可用的那套。

返回：`actions + keepRate + sacrifice + changedCount`。

## 接口

```powershell
python -m server.app
# 或 uvicorn server.app:app --host 0.0.0.0 --port 8000
```

启动后会打印本机、自测页和局域网地址；手机真机联调时用局域网那条。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/` | 网页自测台，点按钮看每个接口的返回 |
| GET | `/api/plan/{planId}` | 取计划 |
| POST | `/api/plan/{planId}/event` | 四态、shifts、ratio、path |
| POST | `/api/plan/{planId}/repair` | 两套方案 / blocked |
| POST | `/api/plan/{planId}/checkin` | 到达打卡；准时确认，晚到给影响和方案 |
| POST | `/api/plan/{planId}/apply` | 应用方案，版本 +1 |
| POST | `/api/plan/{planId}/undo` | 撤销 |
| GET | `/api/weather?lat=&lng=` | 天气（真实优先，失败降级并标注） |
| POST | `/api/reset` | 复位到版本 1，演示前清场用 |

演示 T4 时先用 `POST /api/debug/lock` 锁日落点，再发降雨。

## 位置打卡（主动、不共享轨迹）

只做前台一次性打卡，不做后台持续定位、地理围栏或同行人实时坐标。

```powershell
$body = @{
  nodeId = "n_tea"
  minutes = 20
  memberId = "m_me"
} | ConvertTo-Json

Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/plan/p_sat_guzhen/checkin" `
  -Method Post -ContentType "application/json" -Body $body
```

- `minutes = 0`：返回 `on_time`，只记录“已到达”，不改行程。
- 本人晚到：返回 `late`；同行人晚到时再传 `personId`，返回 `member_late`。
- 方案 A：缩短当前停留，后续完全不动。
- 方案 B：整体顺延，只在受影响节点全部未锁定时提供；若顺延不安全，则改为“跳过当前”。两者都不会自动移走锁定项。
- 方案只是建议；用户点“采用”后才写回计划，之后可以撤销。

Android 行程页底部有「我出发了 / 我到了」。「我出发了」目前只做本地提示；
「我到了」选择节点、本人/同行人、晚到 0/10/20/30 分钟后调用该接口。

## 天气

```powershell
$env:QWEATHER_KEY = "你的和风天气 Key"
python -m server.app
```

没配 Key 或调用失败时，返回 `source: "演示数据（原因）"`、`isDemo: true`、`note` 说明原因，
不会把演示数据伪装成真实预报。真实数据返回 `source: "和风天气"`、`isDemo: false`。

## Android mock

```
fixtures/plan-saturday.json     # GET /plan
fixtures/event-rain-T1.json     # T1 四态
fixtures/repair-T1.json         # 两套方案 + actions
fixtures/event-cancel-T3.json   # T3 餐厅取消
fixtures/repair-T3.json         # T3 只改 1 处
fixtures/blocked-T4.json        # blocked 弹窗
fixtures/weather.json           # 标注 isDemo 的演示天气
```

改完算法执行 `python scripts/make_fixtures.py` 重新生成；它会同时写入
`fixtures/` 和 `android/app/src/main/assets/fixtures/`，两边不会再对不上。

## 两处口径说明

施工图内部有两处矛盾，代码按“让 T1–T4 全部通过”落地：

1. T2 写日落点 `windowLatest 16:40`，但集合晚到 60 分钟后新开始是 16:30，`16:30 > 16:40` 不成立；为命中 T2 的 `invalid`，fixture 把日落点设为 **16:00**。
2. §2.2 写“概率 ≥0.6 且完全覆盖 → invalid”，但 T1 的降雨完全覆盖日落点却期望 `at_risk`；第一版按 T1 实现为 `at_risk`，`invalid` 只来自 cancel/closed 和窗口超时。

要改回原文，只改 `propagate.py` 的 `_direct_hit` 和 fixture 的 `windowLatest`，T4 阻断不受影响。

## W3：能演（缓冲 / 天气 / 自检 / 性能）

### 1. 两份演示计划

```
data/plan-saturday.json    p_sat_guzhen        零缓冲：用来证明"一延误就全崩"
data/plan-slack.json       p_sat_guzhen_slack  有缓冲：用来演示"缓冲吸收延误"
```

启动时自动加载 `data/plan-*.json`，用 `planId` 路径参数选择。
两者节点 id 相同，App 只需换 base 里的计划 id。

**为什么需要两份**：零缓冲的计划里，任何延误都会顶穿整条链，导致
最小修复永远没得选、三个方案算出同一个结果 —— 屏 2 演出来会被问"这不是重复吗"。

### 2. 缓冲现在真的会吸收延误

`propagate.py` 的边传播改成先吃缓冲：

```python
slack  = max(0, (dst.start - src.end) - edge.min_gap)   # 这条边的天然余量
needed = max(0, shifts[src] - slack)                     # 吸不完的部分才顶到下游
```

实测对比（集合晚 30 分钟）：

| 计划 | 影响 | path |
|---|---|---|
| 零缓冲 `p_sat_guzhen` | 12/12 | global |
| 宽松版 `p_sat_guzhen_slack` | 3/12 | local |

### 3. 天气：和风 → 高德 → 演示数据

```powershell
# 项目根目录建 .env（已被 .gitignore 排除，永不提交）
AMAP_KEY=你的高德Web服务Key
QWEATHER_HOST=xxxxxxxx.re.qweatherapi.com   # 可选，和风专属域名
QWEATHER_KEY=你的和风Key
```

- 和风有逐小时降水概率 `pop`，最准；但**必须用账号专属 Host**，公共域名 `devapi.qweather.com` 已停用（老 Key 会 403）
- 高德不需要专属域名，但没有概率，只有天气文字 → 按文字保守估计，依据写进 `basis`
- 都拿不到 → `source: "演示数据（原因）"`、`isDemo: true`、`note` 说明原因，**绝不伪装**

`GET /api/config` 可以查配置状态（只报布尔值，不返回密钥）。

### 4. 两条命令收口 W3

```powershell
python scripts/w3_check.py --base http://127.0.0.1:8000   # 27 项后端自检
python scripts/bench.py                                   # 性能表，直接贴文档
```

`w3_check.py` 覆盖：服务可用、两份计划、全链路（取/事件/方案/应用/撤销）、
锁定冲突必须 blocked、天气真伪与标注、缓冲是否生效。

`bench.py` 实测（12 节点，100 次）：

| 场景 | 影响 | 传播 P50 | 修复 P95 |
|---|---|---|---|
| 降雨 15:00–17:00 | 2/12 | 0.02 ms | 0.87 ms |
| 集合晚 60 分钟 | 12/12 | 0.04 ms | 0.39 ms |
| 午餐取消 | 1/12 | 0.02 ms | 0.75 ms |

一次完整演示约 18 次请求。

### 5. App 侧还差什么

后端已就绪。App 侧的 W3 事项：**真机连一次真实后端 → 录 90 秒 → 彩排**。
五态（空/加载/失败/阻断/离线）和离线缓存已在 Compose 客户端里实现。

## 从偏好生成行程（生成 = 反过来的修复）

```powershell
python -m yingbian generate --city 杭州 --interests 景点,公园,博物馆,咖啡 `
    --must-visit 清河坊历史文化特色街区 --pace normal --max-transit 45
```

或走接口：

```powershell
POST /api/generate
{"city":"杭州","startDate":"2026-11-19","days":2,"interests":["景点","公园","咖啡"],
 "mustVisit":["清河坊历史文化特色街区"],"pace":"normal","maxTransitMin":45}
```

App 的「新建行程」里点日期卡片，会弹出区间日历：
点一次选出发日，再点一天选返程日；打开「灵活天数」则只固定出发日。
不选返程日时由文字里的“3天2晚”“两天一夜”自动解析，最多 7 天。

产出是一张**与 `data/plan-*.json` 同构**的计划图，并且会注册进计划表，
所以生成完可以直接 `/event`、`/repair`、`/apply`、`/undo`。

### 三个设计决定

**① 生成 = 反过来的修复**
先按偏好贪心排一版，再拿**同一套约束**做自检：`_temporal_violations` 查重叠/间隔不足/时长为负，
再跑一遍引擎确认没有节点被判成非 ok。自检不过就自动砍掉最后两个点，并把具体问题写进 `generation.warnings`。

> 注意：只跑 `propagate` 是**查不出**时间重叠的 —— 它的语义是"上游被顶→下游后移"，
> 没有事件时 shifts 全为 0，`needed` 恒为 0。时间校验必须单独做。

**② 必去点自动锁定，且不会被静默丢掉**
`--must-visit` 的点标 `confirmed: true`，且**不受通勤上限过滤**。
搜不到或被 `avoid` 挡掉时，写进 `generation.unresolvedMustVisit` 并给 warning，
App 顶部显示「必去点待确认」——不能假装它已经排进去了。

**③ 排序用估算，最终通勤用高德路径规划**
候选排序仍用直线距离，避免给每个候选点都调接口。
最终排进行程的每条边再调一次高德路径规划，返回：

- `transport.mode`：`walk` / `bicycling` / `transit` / `driving`
- `transport.label`：步行、骑行、地铁几号线、驾车/打车
- `transport.distanceM` / `durationMin`：地图距离与预计分钟数
- `transport.walkM`：这段路要步行多少米（少走路模式按它挑公交方案）
- `transport.chosenBy`：为什么选这种交通（公交优先 / 步行明显更快 / 少走路…）
- `transport.source`：`amap` 或 `estimate`

高德接口不可用时退回保守估算，并明确标成 `estimate`，不伪装成地图结果。
每个节点带 `date`，多日行程按天分组，天与天之间不连边。

交通决策默认“公交优先”：步行/骑行必须比公交快至少 5 分钟才取代公交；
“少走路”则不做长距离步行，公交挑步行最少的方案，公交下车步行≥800 米时才考虑打车。
骑行走高德 v4 骑行接口；公交返回多条方案时按“步行总距离优先、时长其次”选。

### 已知边界

- 高德 POI 的营业时间和门票可能缺失，缺失项会在 `poi.missing` 里标出，需要用户确认
- 停留时长是经验值（景点 90 分、餐饮 60 分、咖啡 40 分），按 `pace` 缩放
- 住宿已支持锚点：填「住哪儿」后，第 1 天晚上回酒店、第 2 天从酒店出发，酒店通勤按高德真实路径算
- 没填住宿时只表示“今晚要住”（`overnight: true`），不估算入住时长，也不假装知道酒店通勤时间
- 住宿还没有房态/房价/可订状态；中途换酒店还不是正式事件
- 风格词（"拍照""夜景"）不能当 POI 关键词检索，会被翻译掉；全被翻译掉时退回默认类别
- **生成结果必须人工过一遍**再拿去演示

## AI 接入：只站两头，不站中间

```
用户说的一句话
      ↓
 【 AI：理解意图 】   yingbian/ai.py  → 结构化偏好 / 结构化事件
      ↓
 【 确定性算法 】     propagate / repair / generate
      ↓
 【 AI：解释结果 】   yingbian/ai.py  → 人话
      ↓
   用户看到的方案
```

**决策层不给模型**：改哪几处、保留率多少、为什么不动锁定节点，必须可复现、可追问。
模型编一个方案出来，我们没法回答"为什么是这三处"——这条边界本身就是评分点。

### 配置

```powershell
# .env
LLM_API_KEY=sk-xxxx
LLM_BASE_URL=https://api.deepseek.com/v1   # 任何 OpenAI 兼容端点
LLM_MODEL=deepseek-chat
```

换厂商只改这三行（通义 / 智谱 / Kimi 都有兼容端点，示例见 `.env.example`）。

### 两个接口

```powershell
POST /api/interpret {"text":"想拍照、不想早起，别爬山"}
→ {"intent":"generate","preferences":{...},"source":{"preferences":"ai"}}

POST /api/interpret {"text":"下午要下雨了，四点下到六点"}
→ {"intent":"event","event":{"type":"rain","from":"16:00","to":"18:00"},"source":{"event":"ai"}}

POST /api/generate  {"text":"轻松一点，想看博物馆，别爬山"}   # 一句话直接生成
```

### 降级：没有 Key 也要能演示

`source` 字段如实标注这次是 `ai` 还是 `rule`：

| 情况 | 行为 |
|---|---|
| 配了 Key 且模型返回合法 JSON | `source: "ai"` |
| 没配 Key / 超时 / 不是 JSON / 字段不合法 | 退回规则解析，`source: "rule"` |
| 模型给了非法时间（如 `25:99`） | 该字段用规则结果顶掉，不让坏值流到排程 |

规则层不是摆设，能处理中文口语时间（"晚上六点到七点"→18:00–19:00、
"下午两点半"→14:30，"轻松一点"不会被当成 1 点）和否定语境（"别爬山"→ `avoid`）。

### 已知边界

- 规则层对**复合否定**和**相对时间**（"后天""下周三"）不可靠，靠模型补
- 事件里的具体节点（取消哪一站）规则层猜不准，默认 `n_lunch`，需要界面让用户确认
- `explain_scheme`（把方案翻译成人话）已实现但还没接到 App 上

## 目录

```
yingbian-core/
├─ data/
│  ├─ plan-saturday.json          标准计划（零缓冲）
│  └─ plan-slack.json             宽松版（有缓冲，演示用）
├─ fixtures/                      Android 离线 mock
├─ yingbian/
│  ├─ models.py                   schema 与时间工具
│  ├─ env.py                      .env 读取（不覆盖已有环境变量）
│  ├─ rules.py                    阈值与三套方案权重
│  ├─ propagate.py                四态传播（含缓冲吸收）
│  ├─ repair.py                   最小修复
│  ├─ weather.py                  和风 → 高德 → 演示数据 三级链
│  ├─ notify.py                   通知文案
│  └─ cli.py                      python -m yingbian ...
├─ server/app.py                  六接口 + 自测页 + 多计划加载
├─ scripts/
│  ├─ make_fixtures.py            从算法重新生成 fixtures
│  ├─ acceptance_w1.py            W1 接口巡检
│  ├─ w3_check.py                 W3 收口自检（27 项）
│  └─ bench.py                    性能基准
├─ tests/                         27 个 unittest
├─ android/                       Compose 客户端
├─ archive/w2-reference/          组员独立参考实现（不参与构建）
├─ check-W1.bat                   双击验收
└─ .github/workflows/ci.yml       push 自动跑测试
```

## 下一步

W3 剩余（全部是 App 侧）：真机连一次真实后端 → 五态走查 → 录 90 秒视频 → 彩排。
W4：性能表定稿、原型图、分工表、匿名自查、打包交件。

