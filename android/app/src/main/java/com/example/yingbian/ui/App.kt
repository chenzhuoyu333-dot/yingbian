package com.example.yingbian.ui

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.OutlinedTextField
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.clickable
import androidx.compose.material3.Surface
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.core.content.ContextCompat
import com.example.yingbian.data.ApiConfig
import com.example.yingbian.data.ApiSettings
import com.example.yingbian.data.LocationHelper
import com.example.yingbian.data.PlanNode
import com.example.yingbian.data.PatrolAlert
import com.example.yingbian.data.displayTitle
import com.example.yingbian.data.ServerDiscovery
import com.example.yingbian.data.TrackBus
import com.example.yingbian.data.TripTrackingService
import com.example.yingbian.data.createRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun YingBianRoot() {
    val context = LocalContext.current
    val settings = remember { ApiSettings(context) }
    var repoVersion by remember { mutableIntStateOf(0) }
    val controller = remember(repoVersion) { PlanController(createRepository(context, settings), settings) }
    val scope = rememberCoroutineScope()
    val locationHelper = remember { LocationHelper(context) }
    val lifecycleOwner = remember(context) { context as? ComponentActivity }
    var foreground by remember {
        mutableStateOf(
            lifecycleOwner?.lifecycle?.currentState?.isAtLeast(Lifecycle.State.RESUMED) == true,
        )
    }
    DisposableEffect(lifecycleOwner) {
        val owner = lifecycleOwner
        if (owner == null) {
            foreground = true
            onDispose { }
        } else {
            val observer = LifecycleEventObserver { _, _ ->
                foreground = owner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)
            }
            owner.lifecycle.addObserver(observer)
            foreground = owner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)
            onDispose { owner.lifecycle.removeObserver(observer) }
        }
    }
    var debugOpen by remember { mutableStateOf(false) }
    var settingsOpen by remember { mutableStateOf(false) }
    var voteOpen by remember { mutableStateOf(false) }
    var activityOpen by remember { mutableStateOf(false) }
    var patrolOpen by remember { mutableStateOf(false) }
    // 到站 / 没按时到：巡检一发现就自动弹，不要求用户先手动点"到了"
    var autoPatrolKey by remember { mutableStateOf("") }
    LaunchedEffect(controller.patrolResult) {
        val result = controller.patrolResult ?: return@LaunchedEffect
        if (controller.patrolDismissed) return@LaunchedEffect
        val urgent = result.alerts.firstOrNull {
            it.kind == "arrived" || it.kind == "late_start"
        } ?: return@LaunchedEffect
        val key = urgent.kind + "|" + urgent.nodeId + "|" + urgent.title
        if (key != autoPatrolKey) {
            autoPatrolKey = key
            patrolOpen = true
        }
    }
    // 住宿按“每晚一个节点”编辑；这里只记当前点开的那一晚
    var lodgingNodeId by remember { mutableStateOf<String?>(null) }
    var stayNode by remember { mutableStateOf<PlanNode?>(null) }
    // 我的自动寻找服务器状态
    var findingServer by remember { mutableStateOf(false) }
    var addNodeOpen by remember { mutableStateOf(false) }
    var refineOpen by remember { mutableStateOf(false) }
    var refineText by remember { mutableStateOf("") }
    var addNodeText by remember { mutableStateOf("") }
    var addAfterNodeId by remember { mutableStateOf<String?>(null) }
    var addAfterMenuOpen by remember { mutableStateOf(false) }
    var addNodeError by remember { mutableStateOf<String?>(null) }
    var addNodeBusy by remember { mutableStateOf(false) }
    var findHint by remember { mutableStateOf("") }
    // 到站自动打卡：本次启动只自动申请一次定位权限，避免反复弹窗
    var askedArrivalPermission by remember { mutableStateOf(false) }

    /** 把一条管家提醒映射成既有的变化处理流程 */
    fun handlePatrolAlert(alert: PatrolAlert) {
        scope.launch {
            when (alert.kind) {
                // 天气：直接走降雨事件（由真实降雨提示触发）
                "weather" -> controller.simulateRain()
                // 来不及了 / 落后：按该节点报一个延后事件，让引擎算方案
                "closing", "behind" -> {
                    controller.reportDelay(alert.nodeId, 30)
                }
                // 已经到站：勾选到达，并顺带看有没有影响
                "arrived" -> {
                    controller.arriveAt(alert.nodeId)
                }
                // 没按时到：按"晚到 30 分钟"算影响，直接给两套改法
                "late_start" -> {
                    controller.reportDelay(alert.nodeId, 30)
                }
                else -> Unit
            }
        }
    }

    /** 手动触发自动寻找（错误页上的按钮） */
    suspend fun findServerManually() {
        findingServer = true
        findHint = ""
        try {
            val found = withContext(Dispatchers.IO) {
                ServerDiscovery.find(
                    known = settings.lastKnownBases + settings.baseUrl,
                    onPhase = { phase -> findHint = phase },
                )
            }
            if (found != null) {
                settings.baseUrl = found
                settings.lastKnownBases = listOf(found)
                findHint = "找到 " + found + "，正在重载…"
                repoVersion += 1
            } else {
                findHint = "没找到。" + ServerDiscovery.describeNetworks()
            }
        } finally {
            findingServer = false
        }
    }

    /** 打开"新建行程"整屏，并顺手把省市清单拉回来 */
    suspend fun openNewPlanPage() {
        controller.openScreen(AppScreen.NewPlan)
        controller.loadRegions()
    }

    suspend fun refreshWeatherFromLocation() {
        val point = withContext(Dispatchers.IO) { locationHelper.currentLocation() }
        if (point == null) {
            Toast.makeText(context, "没取到定位，仍可查看行程本身", Toast.LENGTH_LONG).show()
        } else {
            controller.refreshWeather(point.first, point.second)
        }
    }

    val locationLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        if (grants.values.any { it }) {
            scope.launch { refreshWeatherFromLocation() }
        } else {
            Toast.makeText(context, "没有定位权限，仍可查看行程本身", Toast.LENGTH_SHORT).show()
        }
    }

    fun useMyLocation() {
        if (locationHelper.hasPermission()) {
            scope.launch { refreshWeatherFromLocation() }
        } else {
            locationLauncher.launch(
                arrayOf(
                    Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION,
                ),
            )
        }
    }

    /** 定位检查：拿当前位置问后端我现在该在哪，落后就给改法 */
    suspend fun runLocateCheck() {
        val point = withContext(Dispatchers.IO) { locationHelper.currentLocation() }
        if (point == null) {
            Toast.makeText(
                context,
                "没取到定位：请确认手机定位已打开、并允许本应用使用定位",
                Toast.LENGTH_LONG,
            ).show()
        } else {
            controller.checkLocation(point.first, point.second)
        }
    }

    val locateLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        if (grants.values.any { it }) {
            scope.launch { runLocateCheck() }
        } else {
            Toast.makeText(context, "没有定位权限，无法判断你是否到达", Toast.LENGTH_SHORT).show()
        }
    }

    fun useMyLocationForLocate() {
        if (locationHelper.hasPermission()) {
            scope.launch { runLocateCheck() }
        } else {
            locateLauncher.launch(
                arrayOf(
                    Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION,
                ),
            )
        }
    }

    /** 行程中后台检测：前台服务 + 常驻通知，每 60 秒看一次位置。 */
    fun startTripTracking(quiet: Boolean = false) {
        runCatching {
            ContextCompat.startForegroundService(
                context,
                Intent(context, TripTrackingService::class.java),
            )
            controller.setTracking(true)
            settings.trackingEnabled = true
            settings.trackingStoppedByUser = false
            if (!quiet) {
                Toast.makeText(context, "已开启，状态栏会有一条常驻通知", Toast.LENGTH_SHORT).show()
            }
        }.onFailure { error ->
            controller.setTracking(false)
            Toast.makeText(context, "开启失败：${error.message}", Toast.LENGTH_LONG).show()
        }
    }

    /** 只要授权过就一直检测；打开 App 或回到前台都自动拉起，不用每次点开关。 */
    fun ensureTripTracking() {
        if (!locationHelper.hasPermission()) return
        if (settings.trackingStoppedByUser) return
        startTripTracking(quiet = true)
    }

    fun stopTripTracking() {
        context.stopService(Intent(context, TripTrackingService::class.java))
        controller.setTracking(false)
        settings.trackingEnabled = false
        settings.trackingStoppedByUser = true
    }

    val arrivalPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        if (grants.values.any { it }) {
            // 授权一次就够了：马上开始后台检测，用户不用再点“定位·开”
            startTripTracking(quiet = true)
            scope.launch {
                val point = withContext(Dispatchers.IO) { locationHelper.currentLocation() }
                if (point != null) controller.autoLocate(point.first, point.second)
            }
        }
    }

    // 打开真实行程且还没给定位权限时，自动申请一次；授权后马上检测是否已到
    LaunchedEffect(controller.screen, controller.plan?.planId) {
        if (askedArrivalPermission) return@LaunchedEffect
        if (controller.screen != AppScreen.Plan || controller.plan == null) return@LaunchedEffect
        if (locationHelper.hasPermission()) return@LaunchedEffect
        askedArrivalPermission = true
        arrivalPermissionLauncher.launch(
            arrayOf(
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION,
            ),
        )
    }


    val notificationLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { startTripTracking() }

    val trackingLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        if (grants.values.any { it }) {
            if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(
                    context,
                    Manifest.permission.POST_NOTIFICATIONS,
                ) != PackageManager.PERMISSION_GRANTED
            ) {
                notificationLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            } else {
                startTripTracking()
            }
        } else {
            Toast.makeText(context, "没有定位权限，无法在后台判断到达", Toast.LENGTH_SHORT).show()
        }
    }

    fun requestTracking(on: Boolean) {
        if (!on) {
            stopTripTracking()
            return
        }
        if (!locationHelper.hasPermission()) {
            trackingLauncher.launch(
                arrayOf(
                    Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION,
                ),
            )
            return
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            notificationLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            return
        }
        startTripTracking()
    }

    // 空态也要天气：进到"今天没安排"时按定位取一次，取不到才显示"取不到天气"
    LaunchedEffect(controller.todayEmpty) {
        if (controller.todayEmpty && controller.weather == null) {
            withContext(Dispatchers.IO) { locationHelper.lastKnown() }?.let { point ->
                controller.refreshWeather(point.first, point.second)
            }
        }
    }

    LaunchedEffect(repoVersion) {
        controller.loadHome()
        controller.loadToday()
        controller.joinTrip()
        // 打开就把天气/收口查一遍，不用等第一轮 60 秒巡检
        controller.runPatrol()

        // 打开 App 就自动开始检测（用户主动停过才不启动）
        ensureTripTracking()

        // 启动自愈：连不上就自己找后端（校园网 / 热点 / 任何 Wi-Fi 都试）
        if (!settings.useMock && controller.error != null) {
            val found = withContext(Dispatchers.IO) {
                ServerDiscovery.find(known = settings.lastKnownBases)
            }
            if (found != null) {
                settings.baseUrl = found
                settings.lastKnownBases = listOf(found)
                Toast.makeText(context, "已自动连接到 " + found, Toast.LENGTH_SHORT).show()
                // 地址变了，重建仓储再加载
                repoVersion += 1
                return@LaunchedEffect
            }
        }

        controller.pollLoop()
    }

    // 前台自动感知：后台服务没开时，App 在前台就每分钟看一次。
    // 开启“行程中检测”后交给前台服务，避免重复请求。
    LaunchedEffect(foreground) {
        if (foreground) {
            controller.syncTracking(settings.trackingEnabled)
            ensureTripTracking()
        }
    }
    LaunchedEffect(repoVersion, foreground) {
        if (!foreground) return@LaunchedEffect
        while (true) {
            // 进页面先立刻查一次，之后每 60 秒一次：到站不用再手动点“定位”
            // 不管后台服务开没开，App 在前台就自己查：服务挂了也不会“从来不检查”
            if (controller.plan != null && !controller.loading &&
                locationHelper.hasPermission()
            ) {
                val point = withContext(Dispatchers.IO) { locationHelper.currentLocation(5_000) }
                if (point != null) controller.autoLocate(point.first, point.second)
            }
            delay(60_000)
        }
    }

    // 后台服务每 60 秒推一次结果，接到卡片提示上
    val trackResult by TrackBus.results.collectAsState()
    LaunchedEffect(trackResult) {
        trackResult?.let { controller.applyBackgroundLocate(it) }
    }

    // 勾选到达后的轻提示（不弹窗打断）
    LaunchedEffect(controller.arrivalNotice) {
        controller.arrivalNotice?.let { message ->
            Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
            controller.clearArrivalNotice()
        }
    }

    BackHandler(enabled = controller.screen != AppScreen.Plan) {
        controller.openScreen(AppScreen.Plan)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(
                            text = when (controller.screen) {
                                AppScreen.Home -> "我的计划"
                                AppScreen.NewPlan -> "新建行程"
                                AppScreen.Plan -> controller.plan?.let { planDisplayTitle(it) } ?: "应变"
                                AppScreen.Scheme -> "应变方案"
                                AppScreen.Notify -> "提醒"
                                AppScreen.Todo -> "待办清单"
                                AppScreen.Profile -> "我的"
                            },
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                },
                actions = {
                    IconButton(onClick = { controller.openScreen(AppScreen.Notify) }) {
                        BadgedBox(
                            badge = {
                                if (controller.unseenNotificationCount > 0) {
                                    Badge {
                                        Text(
                                            controller.unseenNotificationCount.toString(),
                                            fontSize = 9.sp,
                                        )
                                    }
                                }
                            },
                        ) {
                            Icon(Icons.Default.Notifications, contentDescription = "提醒")
                        }
                    }
                    // 只有一个入口：加号 → 输入一句话生成行程
                    IconButton(onClick = { scope.launch { openNewPlanPage() } }) {
                        Icon(Icons.Default.Add, contentDescription = "新建行程")
                    }
                    if ((controller.plan?.version ?: 1) > 1) {
                        TextButton(onClick = { scope.launch { controller.requestUndo() } }) {
                            Text("撤销", fontSize = 13.sp)
                        }
                    }
                    IconButton(onClick = { settingsOpen = true }) {
                        Icon(Icons.Default.Settings, contentDescription = "设置")
                    }
                },
            )
        },
        bottomBar = {
            NavigationBar {
                // 只留三个：行程（今天）/ 方案 / 我的
                // 历史列表挪到「我的」，「提醒」并进行程页顶部管家卡
                listOf(
                    AppScreen.Plan,
                    AppScreen.Scheme,
                    AppScreen.Profile,
                ).forEach { screen ->
                    NavigationBarItem(
                        selected = controller.screen == screen,
                        onClick = { controller.openScreen(screen) },
                        icon = { Icon(screenIcon(screen), contentDescription = screen.label) },
                        label = { Text(screen.label, fontSize = 11.sp) },
                    )
                }
            }
        },
    ) { padding ->
        Column(modifier = Modifier.padding(padding).fillMaxSize()) {
            if (controller.loading && controller.plan != null) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }
            // 业务/输入类错误只提醒，不清屏、不丢用户输入。
            // 只有"还没有任何行程 + 连不上后端"才整屏给错误页。
            val banner = controller.error
            if (banner != null && controller.plan != null) {
                Surface(color = Color(0xFFFFF4E5), modifier = Modifier.fillMaxWidth()) {
                    Row(
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = banner,
                            modifier = Modifier.weight(1f),
                            fontSize = 12.sp,
                            color = Color(0xFF8A4B00),
                        )
                        Text(
                            text = "知道了",
                            modifier = Modifier
                                .clickable { controller.clearError() }
                                .padding(horizontal = 8.dp, vertical = 2.dp),
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = AccentPurple,
                        )
                    }
                }
            }
            Box(modifier = Modifier.weight(1f)) {
                when {
                    // 注意："今天没行程"必须在 AppScreen.Plan 分支里判断。
                    // 放在这里会拦掉所有 tab —— 现场表现就是"点哪个都没反应"。
                    controller.empty -> EmptyScreen(onLoad = { scope.launch { controller.load() } })
                    controller.plan == null && controller.error != null -> ErrorScreen(
                        message = controller.error ?: "",
                        onRetry = { scope.launch { controller.load() } },
                        onCache = { controller.useCache() },
                        onFind = { scope.launch { findServerManually() } },
                        finding = findingServer,
                        findHint = findHint,
                    )

                    controller.screen == AppScreen.Home -> HomeScreen(
                        plans = controller.homePlans,
                        loading = controller.homeLoading,
                        onOpen = { id -> scope.launch { controller.openPlan(id) } },
                        onCreate = { scope.launch { openNewPlanPage() } },
                        onDelete = { id -> scope.launch { controller.removePlan(id) } },
                    )

                    controller.screen == AppScreen.Profile -> ProfileScreen(
                        memberName = settings.memberName,
                        memberId = settings.memberId,
                        baseUrl = settings.baseUrl,
                        useMock = settings.useMock,
                        memberCount = controller.members.size,
                        planTitle = controller.plan?.title.orEmpty(),
                        onRename = { name ->
                            settings.memberName = name
                            repoVersion += 1
                        },
                        onOpenSettings = { settingsOpen = true },
                        onOpenDebug = { debugOpen = true },
                        plans = controller.homePlans,
                        onOpenPlan = { id -> scope.launch { controller.openPlan(id) } },
                        onOpenHistory = {
                            scope.launch { controller.loadHome() }
                            controller.openScreen(AppScreen.Home)
                        },
                    )

                    // 新建页不依赖“当前已有行程”：历史清空后也必须能进入。
                    controller.screen == AppScreen.NewPlan -> NewPlanScreen(
                        regions = controller.regions,
                        busy = controller.loading,
                        error = controller.error,
                        onLocate = {
                            // 校准出发点必须用新的定位，不能用上次缓存的点
                            withContext(Dispatchers.IO) { locationHelper.currentLocation(8_000) }
                        },
                        onCreate = { city, start, end, text, place, lat, lng, pace, maxTransit ->
                            scope.launch {
                                controller.createTrip(
                                    city, start, end, text, place, lat, lng, "", pace, maxTransit,
                                )
                                val note = controller.generateNote
                                if (!note.isNullOrBlank()) {
                                    Toast.makeText(context, note, Toast.LENGTH_SHORT).show()
                                    controller.clearGenerateNote()
                                }
                            }
                        },
                    )

                    controller.plan == null -> NoActivePlanScreen(
                        onCreate = { scope.launch { openNewPlanPage() } },
                        onOpenHome = { controller.openScreen(AppScreen.Home) },
                    )

                    else -> {
                        val plan = controller.plan
                        if (plan == null) {
                            // 理论上走不到；真走到了也不要崩，给一个能继续用的界面
                            NoActivePlanScreen(
                                onCreate = { scope.launch { openNewPlanPage() } },
                                onOpenHome = { controller.openScreen(AppScreen.Home) },
                            )
                        } else when (controller.screen) {
                            // 首页在上面的分支已经处理掉了；这里兜底防止万一
                            AppScreen.Home -> LoadingScreen()

                            // 新建页已在外层提前处理，这里只是保证 when 完整。
                            AppScreen.NewPlan -> LoadingScreen()

                            AppScreen.Plan -> if (controller.todayEmpty) {
                                NoPlanTodayScreen(
                                    weather = controller.weather,
                                    weatherLoading = controller.weatherLoading,
                                    weatherError = controller.weatherError,
                                    today = todayIso(),
                                    onNewPlan = { scope.launch { openNewPlanPage() } },
                                    onRefreshWeather = {
                                        scope.launch { refreshWeatherFromLocation() }
                                    },
                                )
                            } else PlanScreen(
                                plan = plan,
                                impact = controller.impact,
                                weather = controller.weather,
                                eventTitle = controller.eventTitle,
                                loading = controller.loading,
                                offline = controller.offline,
                                onRain = { scope.launch { controller.simulateRain() } },
                                onImpact = { controller.openImpact() },
                                onSchemes = { scope.launch { controller.loadSchemes() } },
                                onCheckin = { controller.openCheckin() },
                                onArrive = { node -> scope.launch { controller.toggleArrival(node.id) } },
                                arrivedNodeIds = controller.arrivedNodeIds,
                                arrivalBusyNodeId = controller.arrivalBusyNodeId,
                                locateHint = controller.locateHint,
                                lastAutoCheck = controller.lastAutoCheck,
                                onOpenHintFix = { controller.openLocateHintFix() },
                                trackingOn = controller.trackingOn,
                                locationReady = locationHelper.hasPermission(),
                                onToggleTracking = { on -> requestTracking(on) },
                                weatherLocation = controller.weatherLocation,
                                weatherError = controller.weatherError,
                                weatherLoading = controller.weatherLoading,
                                onUseLocation = { useMyLocation() },
                                onRefreshWeather = { scope.launch { controller.refreshPlanWeather() } },
                                onVote = {
                                    scope.launch {
                                        controller.startVote()
                                        voteOpen = true
                                    }
                                },
                                onActivity = { activityOpen = true },
                                onLocate = { useMyLocationForLocate() },
                                locateLoading = controller.locateLoading,
                                patrol = controller.patrolResult,
                                patrolDismissed = controller.patrolDismissed,
                                onOpenPatrol = { patrolOpen = true },
                                onDismissPatrol = {
                                    controller.dismissPatrol()
                                    Toast.makeText(context, "已收进右上角提醒", Toast.LENGTH_SHORT).show()
                                },
                                memberCount = controller.members.size,
                                voteOpen = controller.vote?.isOpen == true,
                                onEditLodging = { node -> lodgingNodeId = node.id },
                                onAdjustStay = { node ->
                                    if (node.stayBasis.isNotBlank()) {
                                        controller.clearError()
                                        stayNode = node
                                    }
                                    else Toast.makeText(context, "这一站没有可调停留信息", Toast.LENGTH_SHORT).show()
                                },
                                onApplyRecommended = { node ->
                                    val target = node.recommendedStayMin
                                    if (target > 0) {
                                        scope.launch {
                                            controller.updateStay(node.id, target)
                                            val err = controller.error
                                            Toast.makeText(
                                                context,
                                                err ?: "已按建议排 ${formatHours(target)}",
                                                Toast.LENGTH_SHORT,
                                            ).show()
                                        }
                                    }
                                },
                                onAddNode = {
                                    addNodeText = ""
                                    addAfterNodeId = null
                                    addNodeError = null
                                    addNodeOpen = true
                                },
                                onDeleteNode = { node ->
                                    stayNode = null
                                    scope.launch { controller.removeNodeAt(node.id) }
                                },
                                onRefine = {
                                    refineText = ""
                                    refineOpen = true
                                },
                            )

                            AppScreen.Scheme -> SchemeScreen(
                                plan = plan,
                                schemes = controller.schemes,
                                selectedId = controller.selectedSchemeId,
                                loading = controller.loading,
                                onSelect = { controller.selectScheme(it) },
                                onApply = { scope.launch { controller.applySelected() } },
                            )

                            AppScreen.Notify -> NotifyScreen(
                                notifications = controller.notifications,
                                onCall = { callNotification(context, it) },
                                onCopy = { copyNotification(context, it) },
                                onBack = { controller.openScreen(AppScreen.Plan) },
                            )

                            AppScreen.Todo -> TodoScreen(
                                todos = controller.todos,
                                done = controller.todoDone,
                                onToggle = { controller.toggleTodo(it) },
                                onCall = { call(context, it) },
                                onCopy = { copyScript(context, it) },
                                onCompleteAll = { controller.completeAllTodos() },
                                onBack = { controller.openScreen(AppScreen.Plan) },
                            )

                            AppScreen.Profile -> ProfileScreen(
                                memberName = settings.memberName,
                                memberId = settings.memberId,
                                baseUrl = settings.baseUrl,
                                useMock = settings.useMock,
                                memberCount = controller.members.size,
                                planTitle = plan.title,
                                onRename = { name ->
                                    settings.memberName = name
                                    repoVersion += 1
                                },
                                onOpenSettings = { settingsOpen = true },
                                onOpenDebug = { debugOpen = true },
                                plans = controller.homePlans,
                                onOpenPlan = { id -> scope.launch { controller.openPlan(id) } },
                                onOpenHistory = {
                                    scope.launch { controller.loadHome() }
                                    controller.openScreen(AppScreen.Home)
                                },
                            )
                        }
                    }
                }
            }
        }
    }

    val currentPlan = controller.plan
    val currentImpact = controller.impact
    if (controller.undoPreviewOpen) {
        UndoDialog(
            preview = controller.undoPreview,
            onConfirm = {
                scope.launch {
                    controller.undo()
                    Toast.makeText(context, "已撤销到上一版", Toast.LENGTH_SHORT).show()
                }
            },
            onDismiss = { controller.cancelUndo() },
        )
    }
    controller.autoWeatherAlert?.let { alert ->
        WeatherChangeDialog(
            alert = alert,
            onFix = {
                controller.dismissAutoWeather(remember = false)
                handlePatrolAlert(alert)
            },
            onDismiss = {
                controller.dismissAutoWeather()
                Toast.makeText(context, "已收进右上角提醒", Toast.LENGTH_SHORT).show()
            },
        )
    }
    if (controller.schemeSheetOpen && currentPlan != null) {
        SchemeSheet(
            plan = currentPlan,
            schemes = controller.schemes,
            selectedId = controller.selectedSchemeId,
            loading = controller.loading,
            onSelect = { controller.selectScheme(it) },
            onApply = {
                scope.launch {
                    controller.applySelected()
                    Toast.makeText(context, "已采用方案", Toast.LENGTH_SHORT).show()
                }
            },
            onDismiss = { controller.closeSchemes() },
        )
    }
    if (controller.showImpact && currentPlan != null && currentImpact != null) {
        ImpactSheet(
            plan = currentPlan,
            impact = currentImpact,
            eventTitle = controller.eventTitle,
            onDismiss = { controller.closeImpact() },
            onSchemes = { scope.launch { controller.loadSchemes() } },
        )
    }

    controller.blockedMessage?.let { message ->
        BlockedDialog(
            message = message,
            onUnlock = { scope.launch { controller.unlockAndRepair() } },
            onKeep = { controller.dismissBlocked() },
        )
    }

    controller.autoArrived?.let { result ->
        AutoArriveDialog(
            result = result,
            onConfirm = { scope.launch { controller.confirmAutoArrive() } },
            onDismiss = { controller.dismissAutoArrive() },
        )
    }

    if (controller.checkinOpen && currentPlan != null) {
        CheckinSheet(
            plan = currentPlan,
            result = controller.checkinResult,
            loading = controller.checkinLoading,
            error = controller.checkinError,
            selectedSchemeId = controller.checkinSelectedId,
            initialNodeId = controller.checkinInitialNodeId,
            onCheckin = { nodeId, minutes, personId ->
                scope.launch { controller.submitCheckin(nodeId, minutes, personId) }
            },
            onSelectScheme = { controller.selectCheckinScheme(it) },
            onApply = { scope.launch { controller.applyCheckinScheme() } },
            onDismiss = { controller.closeCheckin() },
        )
    }

    val lodgingNode = currentPlan?.nodes?.firstOrNull { it.id == lodgingNodeId }
    if (lodgingNode != null) {
        LodgingDialog(
            initial = lodgingNode.place,
            busy = controller.loading,
            onSave = { name ->
                scope.launch {
                    controller.updateLodging(lodgingNode.id, name)
                    if (controller.error == null) {
                        lodgingNodeId = null
                        controller.generateNote?.let {
                            Toast.makeText(context, it, Toast.LENGTH_SHORT).show()
                            controller.clearGenerateNote()
                        }
                    }
                }
            },
            onDismiss = { lodgingNodeId = null },
        )
    }

    stayNode?.let { node ->
        StayDialog(
            node = node,
            busy = controller.loading,
            error = controller.error,
            onSave = { start, minutes ->
                scope.launch {
                    controller.updateStay(node.id, minutes, start)
                    if (controller.error == null) {
                        stayNode = null
                        controller.generateNote?.let {
                            Toast.makeText(context, it, Toast.LENGTH_SHORT).show()
                            controller.clearGenerateNote()
                        }
                    }
                }
            },
            onDismiss = { stayNode = null },
            // 之前漏传 onDelete，按钮走的是默认空实现 —— 点了没反应
            onDelete = {
                scope.launch {
                    controller.removeNodeAt(node.id)
                    val err = controller.error
                    if (err != null) {
                        // 失败时保留弹窗：让用户看到原因（版本冲突会自动重试一次）
                        Toast.makeText(context, err, Toast.LENGTH_LONG).show()
                    } else {
                        stayNode = null
                        controller.generateNote?.let {
                            Toast.makeText(context, it, Toast.LENGTH_SHORT).show()
                            controller.clearGenerateNote()
                        }
                    }
                }
            },
        )
    }

    controller.locateResult?.let { result ->
        LocateDialog(
            result = result,
            onUseScheme = { scheme ->
                scope.launch {
                    controller.applyLocateScheme(scheme)
                    controller.clearLocateResult()
                }
            },
            onDismiss = { controller.clearLocateResult() },
            onUnlock = { scope.launch { controller.unlockLocateBlocked() } },
        )
    }

    if (voteOpen) {
        val vote = controller.vote
        if (vote != null) {
            VoteSheet(
                vote = vote,
                memberName = controller.memberName,
                members = controller.members,
                onVote = { schemeId -> scope.launch { controller.castVote(schemeId) } },
                onDismiss = { voteOpen = false },
            )
        } else {
            voteOpen = false
        }
    }

    if (activityOpen) {
        ActivityDialog(
            rows = controller.timelineRows,
            members = controller.members,
            onDismiss = { activityOpen = false },
        )
    }

    if (patrolOpen) {
        controller.patrolResult?.let { result ->
            PatrolDialog(
                result = result,
                onHandle = { alert ->
                    patrolOpen = false
                    controller.acknowledgePatrol(alert)
                    handlePatrolAlert(alert)
                },
                onDismiss = {
                    patrolOpen = false
                    controller.dismissPatrol()
                },
            )
        }
    }

    if (refineOpen) {
        AlertDialog(
            onDismissRequest = { refineOpen = false },
            title = { Text("提意见") },
            text = {
                Column {
                    Text("说得越具体，改得越准。", fontSize = 12.sp, color = Muted)
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = refineText,
                        onValueChange = { refineText = it },
                        placeholder = {
                            Text("比如「加上南阳府衙」「不想去咖啡馆」", fontSize = 12.sp)
                        },
                        modifier = Modifier.fillMaxWidth(),
                        minLines = 2,
                    )
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        listOf("加上博物馆", "不想去咖啡馆", "删掉晚饭").forEach { sample ->
                            TextButton(onClick = { refineText = sample }) {
                                Text(sample, fontSize = 11.sp)
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        val text = refineText.trim()
                        if (text.isNotBlank()) {
                            refineOpen = false
                            scope.launch {
                                controller.refinePlan(text)
                                val note = controller.generateNote ?: controller.error
                                if (!note.isNullOrBlank()) {
                                    Toast.makeText(context, note, Toast.LENGTH_LONG).show()
                                }
                                controller.clearGenerateNote()
                            }
                        }
                    },
                ) { Text("改改看") }
            },
            dismissButton = {
                TextButton(onClick = { refineOpen = false }) { Text("取消") }
            },
        )
    }

    if (addNodeOpen) {
        val addNodes = controller.plan?.nodes.orEmpty()
            .filter { !it.overnight }
        val addAnchor = addNodes.firstOrNull { it.id == addAfterNodeId }
        AlertDialog(
            onDismissRequest = { if (!addNodeBusy) addNodeOpen = false },
            title = { Text("加一站") },
            text = {
                Column {
                    Text("写个地名，选好插在哪一站后面；后面的行程会顺延。", fontSize = 12.sp, color = Muted)
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = addNodeText,
                        onValueChange = {
                            addNodeText = it
                            addNodeError = null
                        },
                        placeholder = { Text("比如「西湖音乐喷泉」", fontSize = 12.sp) },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(8.dp))
                    Box {
                        TextButton(onClick = { addAfterMenuOpen = true }, enabled = !addNodeBusy) {
                            Text(
                                "插在：" + (addAnchor?.let { nodeLabel(it) } ?: "行程最后"),
                                fontSize = 12.sp,
                            )
                        }
                        DropdownMenu(
                            expanded = addAfterMenuOpen,
                            onDismissRequest = { addAfterMenuOpen = false },
                        ) {
                            DropdownMenuItem(
                                text = { Text("行程最后") },
                                onClick = {
                                    addAfterNodeId = null
                                    addAfterMenuOpen = false
                                },
                            )
                            addNodes.forEach { node ->
                                DropdownMenuItem(
                                    text = { Text(nodeLabel(node)) },
                                    onClick = {
                                        addAfterNodeId = node.id
                                        addAfterMenuOpen = false
                                    },
                                )
                            }
                        }
                    }
                    addNodeError?.let { message ->
                        Spacer(Modifier.height(4.dp))
                        Text(message, fontSize = 12.sp, color = Color(0xFFE5484D))
                    }
                }
            },
            confirmButton = {
                TextButton(
                    enabled = !addNodeBusy && addNodeText.isNotBlank(),
                    onClick = {
                        val title = addNodeText.trim()
                        if (title.isNotBlank() && !addNodeBusy) {
                            scope.launch {
                                addNodeBusy = true
                                addNodeError = null
                                controller.addNodeHere(title, afterNodeId = addAfterNodeId)
                                val err = controller.error
                                if (err != null) {
                                    addNodeError = friendlyAddNodeError(title, err)
                                    controller.clearError()
                                } else {
                                    addNodeOpen = false
                                    addNodeText = ""
                                    addAfterNodeId = null
                                    Toast.makeText(context, "已加上「" + title + "」", Toast.LENGTH_SHORT).show()
                                }
                                controller.clearGenerateNote()
                                addNodeBusy = false
                            }
                        }
                    },
                ) { Text(if (addNodeBusy) "正在找…" else "加上") }
            },
            dismissButton = {
                TextButton(onClick = { if (!addNodeBusy) addNodeOpen = false }) { Text("取消") }
            },
        )
    }

    if (settingsOpen) {
        SettingsDialog(
            initialBase = settings.baseUrl,
            initialMock = settings.useMock,
            defaultBase = ApiConfig.defaultBase,
            defaultMock = ApiConfig.defaultMock,
            onSave = { base, mock ->
                if (!mock && base.isBlank()) {
                    Toast.makeText(context, "请先填写服务器地址", Toast.LENGTH_SHORT).show()
                } else {
                    settings.baseUrl = base
                    settings.useMock = mock
                    settingsOpen = false
                    repoVersion += 1
                }
            },
            onDebug = {
                settingsOpen = false
                debugOpen = true
            },
            onDismiss = { settingsOpen = false },
        )
    }

    if (debugOpen) {
        DebugDialog(
            onEmpty = {
                debugOpen = false
                controller.startEmpty()
            },
            onFailure = {
                debugOpen = false
                controller.forceFailure()
            },
            onBlocked = {
                debugOpen = false
                scope.launch { controller.demoBlocked() }
            },
            onCancelLunch = {
                debugOpen = false
                scope.launch { controller.demoCancelLunch() }
            },
            onReset = {
                debugOpen = false
                scope.launch { controller.resetDemo() }
            },
            onDismiss = { debugOpen = false },
        )
    }
}

private fun screenIcon(screen: AppScreen): ImageVector = when (screen) {
    AppScreen.Home -> Icons.Default.Menu
    AppScreen.NewPlan -> Icons.Default.Add
    AppScreen.Plan -> Icons.Default.Home
    AppScreen.Scheme -> Icons.Default.List
    AppScreen.Notify -> Icons.Default.Notifications
    AppScreen.Todo -> Icons.Default.CheckCircle
    AppScreen.Profile -> Icons.Default.Person
}

private fun friendlyAddNodeError(title: String, message: String): String {
    val notFound = listOf("没搜到", "未找到", "找不到", "无结果", "没有找到", "NOT_FOUND")
        .any { message.contains(it, ignoreCase = true) }
    return if (notFound) "没找到「$title」，换个更具体的地名再试，比如加上景点全名或城市。" else message
}

private fun nodeLabel(node: PlanNode): String {
    val day = if (node.date.length >= 10) node.date.substring(5).replace('-', '/') + " " else ""
    return "$day${node.start} ${node.displayTitle}"
}

private fun call(context: Context, item: TodoRow) {
    runCatching {
        context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:${item.phone}")))
    }
}

private fun copyScript(context: Context, item: TodoRow) {
    val manager = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    manager.setPrimaryClip(ClipData.newPlainText("话术", item.script))
    Toast.makeText(context, "话术已复制", Toast.LENGTH_SHORT).show()
}

private fun callNotification(context: Context, item: NotificationRow) {
    if (item.phone.isBlank()) return
    runCatching {
        context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:${item.phone}")))
    }
}

private fun copyNotification(context: Context, item: NotificationRow) {
    val manager = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    manager.setPrimaryClip(ClipData.newPlainText("话术", item.script))
    Toast.makeText(context, "话术已复制", Toast.LENGTH_SHORT).show()
}
