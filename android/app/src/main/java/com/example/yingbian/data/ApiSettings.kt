package com.example.yingbian.data

import android.content.Context
import com.example.yingbian.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Build-flavor defaults; runtime overrides live in [ApiSettings]. */
object ApiConfig {
    val defaultBase: String = BuildConfig.DEFAULT_BASE
    val defaultMock: Boolean = BuildConfig.DEFAULT_MOCK
}

/**
 * One place for the backend address and the mock switch.
 * Stored in SharedPreferences so a changed IP survives restarts and reinstalls of the same APK.
 */
class ApiSettings(context: Context) {
    private val prefs =
        context.applicationContext.getSharedPreferences("yingbian_api", Context.MODE_PRIVATE)

    /** 记住连成功过的地址，下次自动寻找先试这些（快很多） */
    var lastKnownBases: List<String>
        get() = prefs.getString(KEY_KNOWN, "")
            ?.split("|")
            ?.filter { it.isNotBlank() }
            .orEmpty()
        set(value) {
            val merged = (value + lastKnownBases).distinct().take(5)
            prefs.edit().putString(KEY_KNOWN, merged.joinToString("|")).apply()
        }

    var baseUrl: String
        get() = prefs.getString(KEY_BASE, null)?.takeIf { it.isNotBlank() } ?: ApiConfig.defaultBase
        set(value) = prefs.edit().putString(KEY_BASE, normalize(value)).apply()

    var useMock: Boolean
        get() = prefs.getBoolean(KEY_MOCK, ApiConfig.defaultMock)
        set(value) = prefs.edit().putBoolean(KEY_MOCK, value).apply()

    /** 上次打开的行程；重开 App 时接着看这一份，而不是回到内置演示 */
    var lastPlanId: String
        get() = prefs.getString(KEY_LAST_PLAN, "").orEmpty()
        set(value) = prefs.edit().putString(KEY_LAST_PLAN, value.trim()).apply()

    /** 行程中后台自动检测位置（前台服务，会有常驻通知）。 */
    var trackingEnabled: Boolean
        get() = prefs.getBoolean(KEY_TRACKING, false)
        set(value) = prefs.edit().putBoolean(KEY_TRACKING, value).apply()

    /** 用户主动点过“停止检测”才记下；否则每次打开 App 都自动在后台查。 */
    var trackingStoppedByUser: Boolean
        get() = prefs.getBoolean(KEY_TRACKING_STOPPED, false)
        set(value) = prefs.edit().putBoolean(KEY_TRACKING_STOPPED, value).apply()

    /** 本机已确认到达的节点；只存在本机，不上传，也不等于“锁定”。 */
    fun arrivedNodes(planId: String): Set<String> {
        if (planId.isBlank()) return emptySet()
        return prefs.getString(KEY_ARRIVED + planId, "").orEmpty()
            .split("|")
            .filter { it.isNotBlank() }
            .toSet()
    }

    fun markArrived(planId: String, nodeId: String) {
        if (planId.isBlank() || nodeId.isBlank()) return
        val merged = arrivedNodes(planId) + nodeId
        prefs.edit().putString(KEY_ARRIVED + planId, merged.joinToString("|")).apply()
    }

    fun unmarkArrived(planId: String, nodeId: String) {
        if (planId.isBlank() || nodeId.isBlank()) return
        val left = arrivedNodes(planId) - nodeId
        prefs.edit().putString(KEY_ARRIVED + planId, left.joinToString("|")).apply()
    }

    /** 通知收件箱：按行程存，最多 40 条，新的在前。到站/天气/方案/撤销都进这里。 */
    fun locationNotices(planId: String): List<LocationNotice> {
        if (planId.isBlank()) return emptyList()
        return prefs.getString(KEY_LOC_NOTICES + planId, "").orEmpty()
            .split("\n")
            .filter { it.isNotBlank() }
            .mapNotNull { line ->
                runCatching {
                    val obj = JSONObject(line)
                    LocationNotice(
                        id = obj.optString("id"),
                        title = obj.optString("title"),
                        text = obj.optString("text"),
                        level = obj.optString("level", "知会").ifBlank { "知会" },
                        person = obj.optString("person", ""),
                        kind = obj.optString("kind", ""),
                    )
                }.getOrNull()
            }
    }

    /** 同 id 覆盖，保证「待确认」变成「已确认」时不会多出一条。 */
    fun upsertLocationNotice(
        planId: String,
        id: String,
        title: String,
        text: String,
        level: String = "知会",
        person: String = "",
        kind: String = "",
    ) {
        if (planId.isBlank() || id.isBlank()) return
        val merged = listOf(LocationNotice(id, title, text, level, person, kind)) +
            locationNotices(planId).filterNot { it.id == id }.take(39)
        val raw = merged.joinToString("\n") {
            JSONObject()
                .put("id", it.id)
                .put("title", it.title)
                .put("text", it.text)
                .put("level", it.level)
                .put("person", it.person)
                .put("kind", it.kind)
                .toString()
        }
        prefs.edit().putString(KEY_LOC_NOTICES + planId, raw).apply()
    }

    /** 已经看过的提醒 id：打开过「提醒」页后写入，红点只统计没看过的。 */
    fun seenNoticeIds(planId: String): Set<String> {
        if (planId.isBlank()) return emptySet()
        return prefs.getString(KEY_NOTICES_SEEN + planId, "").orEmpty()
            .split("|")
            .filter { it.isNotBlank() }
            .toSet()
    }

    fun markNoticesSeen(planId: String, ids: Collection<String>) {
        if (planId.isBlank() || ids.isEmpty()) return
        val merged = (seenNoticeIds(planId) + ids.filter { it.isNotBlank() })
            .toList()
            .takeLast(80)
        prefs.edit().putString(KEY_NOTICES_SEEN + planId, merged.joinToString("|")).apply()
    }

    val hasCustomBase: Boolean
        get() = prefs.getString(KEY_BASE, null) != null

    /**
     * 多人协作的身份。memberId 首次使用时生成并持久化，
     * 昵称可以在设置页改 —— 演示时一台手机叫"张队长"、另一台叫"李队友"。
     */
    val memberId: String
        get() {
            val existing = prefs.getString(KEY_MEMBER_ID, null)
            if (!existing.isNullOrBlank()) return existing
            val generated = "u_" + java.util.UUID.randomUUID().toString().take(8)
            prefs.edit().putString(KEY_MEMBER_ID, generated).apply()
            return generated
        }

    var memberName: String
        get() = prefs.getString(KEY_MEMBER_NAME, null)?.takeIf { it.isNotBlank() }
            ?: ("成员" + memberId.takeLast(2))
        set(value) = prefs.edit().putString(KEY_MEMBER_NAME, value.trim()).apply()

    fun reset() {
        prefs.edit().remove(KEY_BASE).remove(KEY_MOCK).apply()
    }

    fun normalize(raw: String): String {
        var value = raw.trim()
        if (value.isEmpty()) return ""
        if (!value.startsWith("http://") && !value.startsWith("https://")) {
            value = "http://$value"
        }
        return value.trimEnd('/')
    }

    private companion object {
        private const val KEY_KNOWN = "known_bases"
        const val KEY_BASE = "base_url"
        const val KEY_MOCK = "use_mock"
        const val KEY_MEMBER_ID = "member_id"
        const val KEY_MEMBER_NAME = "member_name"
        const val KEY_LAST_PLAN = "last_plan_id"
        const val KEY_TRACKING = "trip_tracking"
        const val KEY_TRACKING_STOPPED = "trip_tracking_stopped"
        const val KEY_ARRIVED = "arrived_nodes_"
        const val KEY_LOC_NOTICES = "loc_notices_"
        const val KEY_NOTICES_SEEN = "notices_seen_"
    }
}

/** 一条到站提醒记录；存本机，重启 App 后仍能在「提醒」页查到。 */
data class LocationNotice(
    val id: String,
    val title: String,
    val text: String,
    /** 知会 / 打断 / 行动：通知页左侧色条用 */
    val level: String = "知会",
    val person: String = "",
    /** arrival / patrol / weather / scheme / undo ... */
    val kind: String = "",
)

/** Returns a human readable result, e.g. "通 · 周六古镇一日游（12 个节点）". */
suspend fun verifyConnection(base: String): String = withContext(Dispatchers.IO) {
    var connection: HttpURLConnection? = null
    try {
        val url = base.trim().trimEnd('/') + "/api/plan/p_sat_guzhen"
        connection = URL(url).openConnection() as HttpURLConnection
        connection.requestMethod = "GET"
        connection.connectTimeout = 5_000
        connection.readTimeout = 8_000
        val code = connection.responseCode
        val text = (if (code in 200..299) connection.inputStream else connection.errorStream)
            ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
        if (code !in 200..299) return@withContext "连不上：HTTP $code"
        val root = JSONObject(text)
        if (!root.optBoolean("ok", false)) {
            val message = root.optJSONObject("error")?.optString("message") ?: "返回异常"
            return@withContext "连不上：$message"
        }
        val plan = root.getJSONObject("data").getJSONObject("plan")
        val nodes = plan.optJSONArray("nodes")?.length() ?: 0
        "通 · ${plan.optString("title")}（$nodes 个节点）"
    } catch (exc: Exception) {
        "连不上：${exc.message ?: exc.javaClass.simpleName}"
    } finally {
        connection?.disconnect()
    }
}
