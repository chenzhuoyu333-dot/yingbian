package com.example.yingbian.data

import org.json.JSONArray
import org.json.JSONObject

data class Alternative(
    val id: String,
    val title: String,
    val indoor: Boolean,
    val start: String,
    val end: String,
    val travelMin: Int,
    val place: String,
    val sacrifice: String,
    val contact: String,
)

data class PlanNode(
    val id: String,
    val type: String,
    val title: String,
    val start: String,
    val end: String,
    val indoor: Boolean,
    val confirmed: Boolean,
    val windowLatest: String?,
    val alternatives: List<Alternative>,
    val place: String,
    val contact: String,
    /** 高德 POI 坐标；生成的站点才有，用来在手机上判断“到站” */
    val lat: Double? = null,
    val lng: Double? = null,
    val persons: List<String>,
    val sacrifice: String,
    /** 多日行程里这个节点属于哪一天（YYYY-MM-DD）；旧计划为空 */
    val date: String = "",
    /** 住宿占位：只表示过夜，不表示停留时长 */
    val overnight: Boolean = false,
    /** 为什么有这一站：城市必看 / 必去 / 偏好 / 顺路 */
    val selectionReason: String = "",
    /** 停留时长怎么来的：经验值 / 用户调整 */
    val stayBasis: String = "",
    /** 是不是真实地点（集合点/交通段没有坐标，只能改开始时间，不能改停留） */
    val hasPoi: Boolean = false,
    /** 按地点类型估的建议停留（分钟）与理由；0 表示旧数据没有 */
    val recommendedStayMin: Int = 0,
    val recommendedStayText: String = "",
    val reason: String = "",
) {
    val durationMin: Int
        get() = (parseMinutes(end) - parseMinutes(start)).coerceAtLeast(0)

    fun startWithShift(shift: Int): String = formatMinutes(parseMinutes(start) + shift)

    fun endWithShift(shift: Int): String = formatMinutes(parseMinutes(end) + shift)
}

/** 住宿没填时，行程里只保留一个“过夜”占位，不反复显示“待定”。 */
val PlanNode.displayTitle: String
    get() = if (overnight && place.isBlank()) "过夜" else title

/**
 * 从上一站到这一站怎么走。source=amap 是高德路径规划，
 * source=estimate 表示接口不可用、使用了本地估算，界面必须如实区分。
 */
data class PlanTransport(
    val mode: String,
    val label: String,
    val distanceM: Int,
    val durationMin: Int,
    /** 这段路里要步行的距离（公交方案尤其重要）；0 表示没有或未知 */
    val walkM: Int,
    /** 为什么选这种交通方式（公交优先/步行更快/少走路等） */
    val chosenBy: String,
    val source: String,
    val text: String,
) {
    val fromMap: Boolean get() = source == "amap"
}

data class PlanEdge(
    val from: String,
    val to: String,
    val minGapMin: Int,
    val transport: PlanTransport? = null,
)

data class Plan(
    val planId: String,
    val title: String,
    val date: String,
    val endDate: String = "",
    val days: Int = 1,
    val version: Int,
    val nodes: List<PlanNode>,
    val edges: List<PlanEdge>,
    /** 生成器给出的提示（必去点没排进去、自检发现问题等）；内置计划为空 */
    val generationWarnings: List<String> = emptyList(),
    /** 用户点名但没排进去的必去点，界面上要标「待确认」 */
    val unresolvedMustVisit: List<String> = emptyList(),
    /** 生成器对用户那句话的理解，例如「3 天 · 杭州 · 想拍照 · 避开爬山」 */
    val understanding: String = "",
) {
    fun node(id: String): PlanNode? = nodes.firstOrNull { it.id == id }
}

data class Impact(
    val states: Map<String, String>,
    val shifts: Map<String, Int>,
    val ratio: Double,
    val path: String,
    val affectedCount: Int,
    val totalCount: Int,
) {
    fun stateOf(nodeId: String): String = states[nodeId] ?: "ok"

    fun shiftOf(nodeId: String): Int = shifts[nodeId] ?: 0
}

data class RepairAction(
    val nodeId: String,
    val action: String,
    val payload: Map<String, String>,
    val reason: String,
    val sacrifice: String,
)

data class RepairScheme(
    val id: String,
    val label: String,
    val keepRate: Double,
    val changedCount: Int,
    val actions: List<RepairAction>,
    val sacrifice: String,
)

data class RepairResult(
    val status: String,
    val schemes: List<RepairScheme>,
    val blockedNode: String?,
    val message: String,
)

/** 一次主动打卡的结果；准时没有方案，晚到才带影响和可执行方案。 */
data class CheckinResult(
    val nodeId: String,
    val nodeTitle: String,
    val status: String,
    val minutes: Int,
    val message: String,
    val impact: Impact?,
    val schemes: List<RepairScheme>,
    val blockedNode: String?,
)

/**
 * 首页"我的计划"里的一张卡片。对应 GET /api/plans 的返回。
 */
data class PlanSummary(
    val planId: String,
    val title: String,
    val date: String,
    val nodeCount: Int,
    val confirmedCount: Int,
    val version: Int,
    val updatedAt: String,
    /** 仓库内置的示范计划：用来讲"零缓冲会全崩"，不建议删 */
    val builtin: Boolean,
)

/**
 * 多人协作：成员。
 */
data class MemberInfo(
    val id: String,
    val name: String,
)

/**
 * 一轮投票。tally 是各方案票数，remainingSec 用来在界面上做倒计时。
 */
data class VoteState(
    val id: String,
    val event: String,
    val options: List<String>,
    val tally: Map<String, Int>,
    val votes: Map<String, String>,
    val status: String,
    val winner: String?,
    val decidedBy: String,
    val remainingSec: Int,
    val defaultScheme: String,
) {
    val isOpen: Boolean get() = status == "open"
    val totalVotes: Int get() = votes.size
}

data class ActivityRow(
    val at: String,
    val name: String,
    val text: String,
)

/**
 * 生成行程的偏好。字段名与后端 /api/generate 的请求体一一对应。
 * 全部有默认值，界面上只需要改用户关心的几项。
 */

/**
 * 定位检查的结果：我现在在哪、计划该在哪、落后多少、能怎么改。
 */
data class LocateResult(
    val status: String,          // on_track | behind | unknown | no_location_data
    val message: String,
    val atNodeTitle: String,
    val atNodeId: String = "",
    val atDistanceM: Int = 0,
    /** 人就在当前目标点 250 米内：可以提示“到了，打卡吗” */
    val arrived: Boolean = false,
    val shouldNodeTitle: String,
    val shouldNodeId: String = "",
    val driftMinutes: Int,
    val schemes: List<RepairScheme>,
    /** 没有可用方案时，卡住的那一站（可以先解锁再重算） */
    val blockedNode: String? = null,
) {
    val isBehind: Boolean get() = status == "behind"
}

/**
 * 到站判定的唯一口径：指针 + 围栏 + 停留（服务端 cursor）。
 *
 * 进围栏（inside）不算到，停够时间（dwell_ok）才算；只看当前站和下一站。
 * 判定的理由都在 message 里，界面上直接展示，不要自己再编一句。
 */
data class CursorResult(
    /** 指针停在哪一站（第一个还没确认的） */
    val cursorNodeId: String = "",
    /** 这次命中的站；不在任何围栏里就是空 */
    val candidateNodeId: String = "",
    val candidateTitle: String = "",
    /** outside | inside | dwell_ok */
    val phase: String = "outside",
    val distanceM: Int = 0,
    val radiusM: Int = 0,
    val dwellMin: Int = 0,
    val stayedMin: Int = 0,
    /** 停留够了、还没确认 → 该弹窗 */
    val prompt: Boolean = false,
    val message: String = "",
) {
    val isDwellOk: Boolean get() = phase == "dwell_ok"
}

/** 一次"按意见修改"的结果 */
data class RefineResult(
    val plan: Plan,
    val applied: List<String>,
    val unsupported: String,
)

/** 一次站点增删的结果：新计划 + 提示 */
data class EditResult(
    val plan: Plan,
    val warnings: List<String>,
)

/** 一条管家提醒 */
data class PatrolAlert(
    val kind: String,       // behind | weather | closing | tight
    val title: String,
    val detail: String,
    val nodeId: String,
    val severity: String,   // info | warn | urgent
    val action: String,
)

/** 巡检结果：要不要打扰用户，为什么 */
data class PatrolResult(
    val needsAttention: Boolean,
    val severity: String,
    val summary: String,
    val alerts: List<PatrolAlert>,
)

/** 撤销预览：点“撤销”之前先让用户看清会退回什么 */
data class UndoChange(
    val nodeId: String,
    val title: String,
    val text: String,
    val at: String = "",
)

data class UndoPreview(
    val canUndo: Boolean,
    val currentVersion: Int,
    val targetVersion: Int,
    val summary: String,
    val changes: List<UndoChange>,
)

/** 省 → 市，用于新建行程时选目的地 */
data class Province(
    val name: String,
    val cities: List<String>,
)

data class GeneratePrefs(
    val city: String = "杭州",
    val date: String = "2026-11-14",
    val startTime: String = "09:30",
    val endTime: String = "20:00",
    val interests: List<String> = listOf("景点", "公园", "博物馆"),
    val mustVisit: List<String> = emptyList(),
    val avoid: List<String> = emptyList(),
    val pace: String = "normal",
    val maxTransitMin: Int = 60,
)

data class Weather(
    val source: String,
    val fetchedAt: String,
    val rainProb: Double,
    val text: String,
    /** 后端明确标注的"这是演示数据"，界面必须显示出来 */
    val isDemo: Boolean = false,
    /** 降雨概率是怎么来的（和风 pop / 高德文字估计），用于解释而非装饰 */
    val basis: String = "",
    /** isDemo 为真时，后端给的原因说明 */
    val note: String = "",
    /** 这份天气属于哪个地点（后端按行程坐标查出来的） */
    val place: String = "",
)

fun parseMinutes(value: String): Int {
    val parts = value.trim().split(":")
    if (parts.size != 2) return 0
    return (parts[0].toIntOrNull() ?: 0) * 60 + (parts[1].toIntOrNull() ?: 0)
}

fun formatMinutes(total: Int): String {
    val minutes = ((total % 1440) + 1440) % 1440
    return "%02d:%02d".format(minutes / 60, minutes % 60)
}

fun applyActions(plan: Plan, actions: List<RepairAction>): Plan {
    var nodes = plan.nodes
    for (action in actions) {
        nodes = when (action.action) {
            "shift_all" -> {
                val minutes = action.payload["minutes"]?.toIntOrNull() ?: 0
                val ids = action.payload["nodeIds"].orEmpty()
                    .split(",")
                    .filter { it.isNotBlank() }
                    .toSet()
                nodes.map { node ->
                    if (node.id !in ids) node
                    else node.copy(
                        start = node.startWithShift(minutes),
                        end = node.endWithShift(minutes),
                    )
                }
            }

            "shift" -> {
                val minutes = action.payload["minutes"]?.toIntOrNull() ?: 0
                nodes.map { node ->
                    if (node.id != action.nodeId) node
                    else node.copy(
                        start = node.startWithShift(minutes),
                        end = node.endWithShift(minutes),
                    )
                }
            }

            "replace" -> {
                val alternativeId = action.payload["alternativeId"]
                nodes.map { node ->
                    if (node.id != action.nodeId) node
                    else {
                        val alternative = node.alternatives.firstOrNull { it.id == alternativeId }
                        if (alternative == null) node
                        else node.copy(
                            title = alternative.title,
                            indoor = alternative.indoor,
                            start = alternative.start,
                            end = alternative.end,
                            place = alternative.place,
                            contact = alternative.contact.ifBlank { node.contact },
                            sacrifice = alternative.sacrifice,
                        )
                    }
                }
            }

            "trim" -> {
                val minutes = action.payload["minutes"]?.toIntOrNull() ?: 0
                nodes.map { node ->
                    if (node.id != action.nodeId) node
                    else node.copy(start = node.startWithShift(minutes))
                }
            }

            "drop" -> nodes.filterNot { it.id == action.nodeId }
            else -> nodes
        }
    }
    val ids = nodes.map { it.id }.toSet()
    return plan.copy(
        version = plan.version + 1,
        nodes = nodes,
        edges = plan.edges.filter { it.from in ids && it.to in ids },
    )
}

object PlanJson {
    private const val SAME_RESULT_LABEL = "两种偏好结果一致"

    private fun JSONObject.text(key: String): String = if (isNull(key)) "" else optString(key, "")

    private fun JSONObject.stringMap(): Map<String, String> {
        val result = linkedMapOf<String, String>()
        val iterator = keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            val value = opt(key)
            result[key] = if (value is JSONArray) {
                (0 until value.length()).joinToString(",") { value.optString(it) }
            } else {
                value?.toString().orEmpty()
            }
        }
        return result
    }

    private fun JSONObject.intMap(): Map<String, Int> {
        val result = linkedMapOf<String, Int>()
        val iterator = keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            result[key] = optInt(key, 0)
        }
        return result
    }

    private fun JSONArray.objects(): List<JSONObject> =
        (0 until length()).mapNotNull { index -> optJSONObject(index) }

    // 字符串数组要单独取：objects() 只拿 JSONObject，警告列表会被整段丢掉
    private fun JSONArray.strings(): List<String> =
        (0 until length()).mapNotNull { index ->
            optString(index, "").takeIf { it.isNotBlank() }
        }

    fun parsePlan(raw: JSONObject): Plan {
        val nodes = raw.optJSONArray("nodes")?.objects().orEmpty().map { item ->
            PlanNode(
                id = item.text("id"),
                type = item.text("type"),
                title = item.text("title"),
                start = item.text("start"),
                end = item.text("end"),
                indoor = item.optBoolean("indoor", true),
                confirmed = item.optBoolean("confirmed", false),
                windowLatest = item.text("windowLatest").ifBlank { null },
                alternatives = item.optJSONArray("alternatives")?.objects().orEmpty().map { alt ->
                    Alternative(
                        id = alt.text("id"),
                        title = alt.text("title"),
                        indoor = alt.optBoolean("indoor", true),
                        start = alt.text("start"),
                        end = alt.text("end"),
                        travelMin = alt.optInt("travelMin", 0),
                        place = alt.text("place"),
                        sacrifice = alt.text("sacrifice"),
                        contact = alt.text("contact"),
                    )
                },
                place = item.text("place"),
                contact = item.text("contact"),
                lat = item.optJSONObject("poi")
                    ?.optDouble("lat", Double.NaN)
                    ?.takeIf { !it.isNaN() },
                lng = item.optJSONObject("poi")
                    ?.optDouble("lng", Double.NaN)
                    ?.takeIf { !it.isNaN() },
                persons = item.optJSONArray("persons")?.let { array ->
                    (0 until array.length()).map { index -> array.optString(index) }
                }.orEmpty(),
                sacrifice = item.text("sacrifice"),
                date = item.text("date"),
                overnight = item.optBoolean("overnight", false),
                selectionReason = item.text("selectionReason"),
                stayBasis = item.text("stayBasis"),
                hasPoi = item.optJSONObject("poi") != null,
                recommendedStayMin = item.optInt("recommendedStayMin", 0),
                recommendedStayText = item.text("recommendedStayText"),
                reason = item.text("reason"),
            )
        }
        val edges = raw.optJSONArray("edges")?.objects().orEmpty().map { item ->
            val transport = item.optJSONObject("transport")?.let { t ->
                PlanTransport(
                    mode = t.text("mode"),
                    label = t.text("label"),
                    distanceM = t.optInt("distanceM", 0),
                    durationMin = t.optInt("durationMin", 0),
                    walkM = t.optInt("walkM", 0),
                    chosenBy = t.text("chosenBy"),
                    source = t.text("source").ifBlank { "estimate" },
                    text = t.text("text"),
                )
            }
            PlanEdge(
                from = item.text("from"),
                to = item.text("to"),
                minGapMin = item.optInt("minGapMin", 0),
                transport = transport,
            )
        }
        // 生成器把这些放在 generation 字段里；内置计划没有这一段，读成空即可
        val generation = raw.optJSONObject("generation")
        val warnings = generation?.optJSONArray("warnings")?.strings().orEmpty()
        val unresolved = generation?.optJSONArray("unresolvedMustVisit")?.strings().orEmpty()
        val humanSummary = generation?.optString("humanSummary", "").orEmpty()

        return Plan(
            planId = raw.text("planId"),
            title = raw.text("title"),
            date = raw.text("date"),
            endDate = raw.text("endDate"),
            days = raw.optInt("days", generation?.optInt("days", 1) ?: 1).coerceAtLeast(1),
            version = raw.optInt("version", 1),
            nodes = nodes,
            edges = edges,
            generationWarnings = warnings,
            unresolvedMustVisit = unresolved,
            understanding = humanSummary,
        )
    }

    fun parseImpact(data: JSONObject): Impact = Impact(
        states = data.optJSONObject("states")?.stringMap().orEmpty(),
        shifts = data.optJSONObject("shifts")?.intMap().orEmpty(),
        ratio = data.optDouble("ratio", 0.0),
        path = data.text("path").ifBlank { "local" },
        affectedCount = data.optInt("affectedCount", 0),
        totalCount = data.optInt("totalCount", 0),
    )

    fun parseRepair(data: JSONObject): RepairResult {
        val schemes = data.optJSONArray("schemes")?.objects().orEmpty().map { item ->
            parseScheme(item)
        }.let(::dedupeSchemes)
        return RepairResult(
            status = data.text("status").ifBlank { "ok" },
            schemes = schemes,
            blockedNode = data.text("blockedNode").ifBlank { null },
            message = data.text("message"),
        )
    }

    private fun parseScheme(item: JSONObject): RepairScheme = RepairScheme(
        id = item.text("id"),
        label = item.text("label"),
        keepRate = item.optDouble("keepRate", 1.0),
        changedCount = item.optInt("changedCount", 0),
        actions = item.optJSONArray("actions")?.objects().orEmpty().map { action ->
            RepairAction(
                nodeId = action.text("nodeId"),
                action = action.text("action"),
                payload = action.optJSONObject("payload")?.stringMap().orEmpty(),
                reason = action.text("reason"),
                sacrifice = action.text("sacrifice"),
            )
        },
        sacrifice = item.text("sacrifice"),
    )

    private fun schemeSignature(scheme: RepairScheme): String =
        scheme.actions.joinToString("|") { action ->
            val payload = action.payload.toSortedMap().entries.joinToString(",") { (key, value) ->
                "$key=$value"
            }
            "${action.nodeId}:${action.action}:$payload"
        }

    private fun dedupeSchemes(schemes: List<RepairScheme>): List<RepairScheme> {
        if (schemes.size < 2) return schemes
        val unique = mutableListOf<RepairScheme>()
        val seen = mutableMapOf<String, Int>()
        schemes.forEach { scheme ->
            val signature = schemeSignature(scheme)
            val index = seen[signature]
            if (index == null) {
                seen[signature] = unique.size
                unique += scheme
            } else {
                unique[index] = unique[index].copy(label = SAME_RESULT_LABEL)
            }
        }
        return unique
    }

    fun parseCheckin(data: JSONObject): CheckinResult = CheckinResult(
        nodeId = data.text("nodeId"),
        nodeTitle = data.text("nodeTitle"),
        status = data.text("status").ifBlank { "on_time" },
        minutes = data.optInt("minutes", 0),
        message = data.text("message"),
        impact = data.optJSONObject("impact")?.let { parseImpact(it) },
        schemes = data.optJSONArray("schemes")?.objects().orEmpty()
            .map { parseScheme(it) }
            .let(::dedupeSchemes),
        blockedNode = data.text("blockedNode").ifBlank { null },
    )

    fun parseWeather(data: JSONObject): Weather = Weather(
        source = data.text("source"),
        fetchedAt = data.text("fetchedAt"),
        rainProb = data.optDouble("next2hRainProb", 0.0),
        text = data.text("text"),
        isDemo = data.optBoolean("isDemo", false),
        basis = data.optString("basis", ""),
        note = data.optString("note", ""),
        place = data.optString("place", ""),
    )

    fun parseVote(raw: JSONObject): VoteState {
        val tally = linkedMapOf<String, Int>()
        raw.optJSONObject("tally")?.let { obj ->
            val keys = obj.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                tally[key] = obj.optInt(key, 0)
            }
        }
        val votes = linkedMapOf<String, String>()
        raw.optJSONObject("votes")?.let { obj ->
            val keys = obj.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                votes[key] = obj.optString(key, "")
            }
        }
        val options = raw.optJSONArray("options")?.let { arr ->
            (0 until arr.length()).map { arr.optString(it, "") }.filter { it.isNotBlank() }
        } ?: listOf("A", "B")

        val event = raw.optJSONObject("event")
        val eventText = when {
            event == null -> "行程变化"
            event.optString("type") == "rain" ->
                "${event.optString("from")}–${event.optString("to")} 降雨"
            event.optString("type") == "delay" ->
                "延后 ${event.optInt("minutes", 0)} 分钟"
            event.optString("type") == "cancel" -> "取消一个安排"
            else -> "行程变化"
        }

        return VoteState(
            id = raw.optString("id", ""),
            event = eventText,
            options = options,
            tally = tally,
            votes = votes,
            status = raw.optString("status", "open"),
            winner = raw.optString("winner", "").ifBlank { null },
            decidedBy = raw.optString("decidedBy", ""),
            remainingSec = raw.optInt("remainingSec", 0),
            defaultScheme = raw.optString("defaultScheme", "B"),
        )
    }


    fun parseLocate(data: JSONObject): LocateResult {
        // schemes 的结构和 repair 一致，直接复用解析
        val schemes = runCatching { parseRepair(data).schemes }.getOrDefault(emptyList())
        return LocateResult(
            status = data.optString("status", "unknown"),
            message = data.optString("message", ""),
            atNodeTitle = data.optString("atNodeTitle", ""),
            atNodeId = data.optString("atNodeId", ""),
            atDistanceM = data.optInt("atDistanceM", 0),
            arrived = data.optBoolean("arrived", false),
            shouldNodeTitle = data.optString("shouldNodeTitle", ""),
            shouldNodeId = data.optString("shouldNodeId", ""),
            driftMinutes = data.optInt("driftMinutes", 0),
            schemes = schemes,
            blockedNode = data.optString("blockedNode", "").ifBlank { null },
        )
    }

    fun parseCursor(data: JSONObject): CursorResult =
        CursorResult(
            cursorNodeId = data.optString("cursor", ""),
            candidateNodeId = data.optString("candidate", ""),
            candidateTitle = data.optString("candidateTitle", ""),
            phase = data.optString("phase", "outside"),
            distanceM = data.optInt("distanceM", 0),
            radiusM = data.optInt("radiusM", 0),
            dwellMin = data.optInt("dwellMin", 0),
            stayedMin = data.optInt("stayedMin", 0),
            prompt = data.optBoolean("prompt", false),
            message = data.optString("message", ""),
        )

    fun parseRefine(data: JSONObject): RefineResult =
        RefineResult(
            plan = parsePlan(data.getJSONObject("plan")),
            applied = data.optJSONArray("applied")?.strings().orEmpty(),
            unsupported = data.optString("unsupported", ""),
        )

    fun parseEdit(data: JSONObject): EditResult =
        EditResult(
            plan = parsePlan(data.getJSONObject("plan")),
            warnings = data.optJSONArray("warnings")?.strings().orEmpty(),
        )

    fun parsePatrol(data: JSONObject): PatrolResult =
        PatrolResult(
            needsAttention = data.optBoolean("needsAttention", false),
            severity = data.optString("severity", "none"),
            summary = data.optString("summary", ""),
            alerts = data.optJSONArray("alerts")?.objects().orEmpty().map { item ->
                PatrolAlert(
                    kind = item.optString("kind", ""),
                    title = item.optString("title", ""),
                    detail = item.optString("detail", ""),
                    nodeId = item.optString("nodeId", ""),
                    severity = item.optString("severity", "info"),
                    action = item.optString("action", ""),
                )
            },
        )

    fun parseUndoPreview(data: JSONObject): UndoPreview =
        UndoPreview(
            canUndo = data.optBoolean("canUndo", false),
            currentVersion = data.optInt("currentVersion", 1),
            targetVersion = data.optInt("targetVersion", 1),
            summary = data.optString("summary", ""),
            changes = data.optJSONArray("changes")?.objects().orEmpty().map { item ->
                UndoChange(
                    nodeId = item.text("nodeId"),
                    title = item.text("title"),
                    text = item.text("text"),
                    at = item.text("at"),
                )
            },
        )

    fun parseRegions(data: JSONObject): List<Province> =
        data.optJSONArray("provinces")?.objects().orEmpty().map { item ->
            Province(
                name = item.text("name"),
                cities = item.optJSONArray("cities")?.strings().orEmpty(),
            )
        }

    fun parsePlans(data: JSONObject): List<PlanSummary> =
        data.optJSONArray("plans")?.objects().orEmpty().map { item ->
            PlanSummary(
                planId = item.text("planId"),
                title = item.text("title"),
                date = item.text("date"),
                nodeCount = item.optInt("nodeCount", 0),
                confirmedCount = item.optInt("confirmedCount", 0),
                version = item.optInt("version", 1),
                updatedAt = item.text("updatedAt"),
                builtin = item.optBoolean("builtin", false),
            )
        }

    fun parseMembers(data: JSONObject): List<MemberInfo> =
        data.optJSONArray("members")?.objects().orEmpty().map { item ->
            MemberInfo(id = item.text("id"), name = item.text("name"))
        }

    fun parseActivity(data: JSONObject): List<ActivityRow> =
        data.optJSONArray("activity")?.objects().orEmpty().map { item ->
            ActivityRow(
                at = item.text("at"),
                name = item.text("name"),
                text = item.text("text"),
            )
        }
}
