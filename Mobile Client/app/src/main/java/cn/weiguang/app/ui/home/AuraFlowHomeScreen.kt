package cn.weiguang.app.ui.home

import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import cn.weiguang.app.EditorDraft
import cn.weiguang.app.AppViewModel
import cn.weiguang.app.capture.CaptureRuntime
import cn.weiguang.app.data.LocalDecision
import cn.weiguang.app.data.LocalEvent
import cn.weiguang.app.home.*
import kotlinx.coroutines.delay
import org.json.JSONObject
import java.time.Instant
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

@Composable
fun AuraFlowHomeScreen(
    model: AppViewModel,
    events: List<LocalEvent>,
    decisions: List<LocalDecision>,
    onImage: () -> Unit,
    onCalendar: () -> Unit,
    onAgent: () -> Unit,
    onPrivacy: () -> Unit = {},
    sharedClue: @Composable () -> Unit = {},
) {
    val session by model.session.collectAsStateWithLifecycle()
    val captureStatus by CaptureRuntime.status.collectAsStateWithLifecycle()
    val captureGrant by model.captureGrant.collectAsStateWithLifecycle()
    val privacyStats by model.privacyStats.collectAsStateWithLifecycle()

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle, session?.accountKey) {
        val current = session ?: return@LaunchedEffect
        if (current.endpoint == "offline") return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                model.refreshHomeSdui()
                try {
                    model.repository.homeUpdates(current.accountKey).collect { model.refreshHomeSdui() }
                } catch (e: kotlinx.coroutines.CancellationException) { throw e }
                catch (_: Exception) { /* Reconnect after refreshing the session and snapshot. */ }
                val localGateway = current.endpoint in setOf("http://127.0.0.1:8765", "http://10.0.2.2:8765")
                delay(if (cn.weiguang.app.BuildConfig.DEBUG && localGateway) 2_000L else 60_000L)
            }
        }
    }
    val sdui by remember(model, events, decisions) { derivedStateOf { model.effectiveHomeSdui(events, decisions) } }
    var now by remember { mutableStateOf(ZonedDateTime.now()) }
    val agenda = remember(sdui, now) { sdui.agenda(now) }
    val localContext = sdui.localContext?.takeUnless { sdui.showcaseMode }
    val homeCity = localContext?.city
    val weatherStatus = localContext?.weather?.status
    var showCityDialog by remember(session?.accountKey) { mutableStateOf(false) }
    var placeEventId by remember(session?.accountKey) { mutableStateOf<String?>(null) }
    LaunchedEffect(session?.accountKey, homeCity?.code, weatherStatus) {
        if (homeCity != null && weatherStatus == "not_loaded") model.homeRefreshWeather()
    }
    var activeDetailId by remember(session?.accountKey, sdui.showcaseMode) { mutableStateOf<String?>(null) }
    var gapSheetCardId by remember { mutableStateOf<String?>(null) }
    var alertSheetCardId by remember { mutableStateOf<String?>(null) }
    var showDirector by remember { mutableStateOf(false) }
    var archivedExpanded by remember { mutableStateOf(false) }
    var liveHistoryExpanded by rememberSaveable { mutableStateOf(false) }
    val listState = rememberLazyListState()

    // Particle FX trigger state
    var fxKey by remember { mutableIntStateOf(0) }
    var fxColor by remember { mutableStateOf(AuraColors.Travel) }
    var fxVapor by remember { mutableStateOf(false) }

    val triggerMistDismiss: (String) -> Unit = { cardId ->
        fxColor = AuraColors.Explore
        fxVapor = true
        fxKey += 1
        model.homeDismissMisjudgment(cardId)
    }

    LaunchedEffect(Unit) {
        while (true) {
            delay((60 - now.second) * 1000L)
            now = ZonedDateTime.now()
        }
    }

    val activeDetailCard = sdui.findCard(activeDetailId)
    var detailWire by remember(session?.accountKey, activeDetailId) { mutableStateOf<JSONObject?>(null) }
    val detailDeepLinks = remember(detailWire) { AuraDeepLink.listFromDetail(detailWire) }
    LaunchedEffect(session?.accountKey, activeDetailId, activeDetailCard, sdui.timelineIds != null) {
        val account = session?.accountKey ?: return@LaunchedEffect
        val id = activeDetailId ?: return@LaunchedEffect
        if (sdui.timelineIds == null) return@LaunchedEffect
        try { detailWire = model.repository.homeDetail(account, id) }
        catch (error: kotlinx.coroutines.CancellationException) { throw error }
        catch (_: Exception) { detailWire = null }
    }
    val venueQuery = activeDetailCard?.takeIf { it.lifecycleStage == LifecycleStage.CONFIRMED && !sdui.showcaseMode }
        ?.scheduleDetails?.recommendation
    val recommendationAccount = session?.takeUnless { it.endpoint == "offline" }?.accountKey
    var venueResults by remember(recommendationAccount, activeDetailId, venueQuery) { mutableStateOf<ScheduleVenueResults?>(null) }
    var venueAttempt by remember(activeDetailId) { mutableIntStateOf(0) }
    LaunchedEffect(recommendationAccount, activeDetailId, venueQuery, venueAttempt) {
        val account = recommendationAccount ?: return@LaunchedEffect
        val id = activeDetailId ?: return@LaunchedEffect
        if (venueQuery == null) return@LaunchedEffect
        venueResults = null
        try {
            venueResults = ScheduleVenueResults.fromJson(model.repository.homeRecommendations(account, id))
        } catch (error: kotlinx.coroutines.CancellationException) {
            throw error
        } catch (_: Exception) {
            venueResults = ScheduleVenueResults(emptyList(), "", "暂时无法获取推荐，请稍后重试。")
        }
    }
    val effectiveThemeKey by remember(activeDetailCard, model.homePillTheme, sdui.showcaseMode, sdui.activeTheme, agenda) {
        derivedStateOf {
            activeDetailCard?.themeKey ?: model.homePillTheme
                ?: if (sdui.showcaseMode) sdui.activeTheme
                else agenda.today.firstOrNull()?.card?.themeKey ?: "explore"
        }
    }
    val alertCard by remember(sdui) {
        derivedStateOf {
            sdui.events.firstOrNull { it.connectorToNext?.connectorState == ConnectorState.ALERT_PULSE }
        }
    }
    val hasRunningAgent by remember(model.agentTasks) {
        derivedStateOf {
            model.agentTasks.any { it.optString("status") in setOf("queued", "running") }
        }
    }
    val resolvedMascotState by remember(
        sdui.mascotState,
        alertCard,
        model.homePillActive,
        model.busy,
        hasRunningAgent,
        captureGrant,
        captureStatus.connected,
        sdui.dayMode,
        agenda,
    ) {
        derivedStateOf {
            val serverMascot = sdui.mascotState
            when {
                alertCard != null -> MascotState.ALERTING
                model.homePillActive || model.busy || hasRunningAgent -> MascotState.THINKING
                captureGrant != null && captureGrant?.paused == false && captureStatus.connected -> MascotState.LISTENING
                serverMascot != null -> serverMascot
                sdui.dayMode == DayMode.REST_MODE || (!sdui.showcaseMode && agenda.today.isEmpty()) -> MascotState.SLEEPING
                else -> MascotState.SLEEPING
            }
        }
    }

    val pillSensing = model.homePillActive || model.busy || hasRunningAgent
    val pillSensingText = when {
        model.homePillActive -> model.homePillText
        hasRunningAgent -> "SuperAgent 正在整理线索并校验冲突…"
        model.busy -> "正在同步线索与 AuraFlow 日程"
        else -> ""
    }
    val mascotTitle = when (resolvedMascotState) {
        MascotState.ALERTING -> "行程变动预警"
        MascotState.THINKING -> "正在更新"
        MascotState.LISTENING -> "端侧记录中"
        MascotState.SLEEPING -> if (sdui.showcaseMode) "全场景示例"
            else if (agenda.today.isEmpty()) "今日静静守候"
            else "今日行程"
    }
    val mascotDetail = when (resolvedMascotState) {
        MascotState.ALERTING -> alertCard?.connectorToNext?.label ?: "监测到行程异常，点此查看 B 计划"
        MascotState.THINKING -> pillSensingText
        MascotState.LISTENING -> "已连接本机 OCR · ${captureGrant?.title.orEmpty()}（敏感信息本地脱敏）"
        MascotState.SLEEPING -> when {
            sdui.showcaseMode -> "点击卡片查看 3D 凭证，或点击「示例日程」切换场景"
            agenda.today.isEmpty() -> "添加日程，或导入聊天截图，小助手会自动为你排程。"
            else -> "下一项：${agenda.today.first().card.time} ${agenda.today.first().card.title}"
        }
    }

    val dateTitle = remember(now) { DateTimeFormatter.ofPattern("M月d日").format(now) }
    val weekday = remember(now) { DateTimeFormatter.ofPattern("EEEE", java.util.Locale.SIMPLIFIED_CHINESE).format(now) }
    val todaySummary by remember(sdui, agenda) {
        derivedStateOf {
            val todayCards = if (sdui.showcaseMode) sdui.events else (agenda.today + agenda.unscheduled).map { it.card }
            val proposalCount = todayCards.count { it.lifecycleStage == LifecycleStage.PROPOSAL }
            "$weekday · ${todayCards.size} 项安排${if (proposalCount > 0) " · $proposalCount 项待确认" else ""}"
        }
    }

    Box(modifier = Modifier.fillMaxSize()) {
        KineticAuroraBackground(themeKey = effectiveThemeKey, modifier = Modifier.matchParentSize())

        LazyColumn(
            state = listState,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 18.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            item(key = "home-date-header", contentType = "header") {
                Row(
                    modifier = Modifier.fillMaxWidth().testTag("home-date"),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(dateTitle, color = AuraColors.TextPrimary, fontSize = 28.sp, fontWeight = FontWeight.Bold)
                        Text(todaySummary, color = AuraColors.TextSecondary, fontSize = 12.sp)
                    }
                    localContext?.let {
                        HomeWeatherButton(it, enabled = !model.busy) { showCityDialog = true }
                    }
                }
            }

            item(key = "home-shared-clue", contentType = "shared-clue") {
                sharedClue()
            }

            item(key = "home-mascot-header", contentType = "mascot-header") {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    AuraMascotHeader(
                        state = resolvedMascotState,
                        title = mascotTitle,
                        detail = mascotDetail,
                        privacyStats = privacyStats,
                        onAlertClick = alertCard?.let { card -> { alertSheetCardId = card.id } },
                        onPrivacyClick = onPrivacy,
                    )
                    if (sdui.showcaseMode) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            ActionGlassChip("示例日程", Icons.Outlined.Tune, AuraColors.Rose, !model.busy, onClick = { showDirector = true })
                            ActionGlassChip(if (sdui.dayMode == DayMode.EMPTY_EXPLORE) "查看时间轴" else "看看附近",
                                Icons.Outlined.Explore, AuraColors.Explore, !model.busy, onClick = {
                                    val nextMode = if (sdui.dayMode == DayMode.EMPTY_EXPLORE) "ACTIVE_TIMELINE" else "EMPTY_EXPLORE"
                                    model.homeSetDayMode(nextMode)
                                })
                        }
                    }
                }
            }

            item(key = "home-action-chips", contentType = "action-chips") {
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    if (!sdui.showcaseMode) ActionGlassChip("＋ 添加日程", Icons.Outlined.EventAvailable,
                        AuraColors.Rose, !model.busy, onClick = { model.openEditor(EditorDraft(type = "schedule")) })
                    ActionGlassChip(
                        label = "云端事项",
                        icon = Icons.Outlined.Cloud,
                        accent = AuraColors.Rose,
                        enabled = !model.busy && session?.endpoint != "offline",
                        modifier = Modifier.testTag("open-agent"),
                        onClick = onAgent
                    )
                    ActionGlassChip(
                        label = "导入截图",
                        icon = Icons.Outlined.ImageSearch,
                        accent = AuraColors.Rose,
                        enabled = !model.busy,
                        onClick = onImage
                    )
                    ActionGlassChip("导入日历", Icons.Outlined.DateRange, AuraColors.Office, !model.busy, onClick = onCalendar)
                    ActionGlassChip(
                        label = if (sdui.showcaseMode) "返回我的日程" else "体验示例",
                        icon = Icons.Outlined.Bolt,
                        accent = AuraColors.Explore,
                        enabled = !model.busy,
                        onClick = { model.homeSimulate(if (sdui.showcaseMode) "exit_showcase" else "load_showcase") }
                    )
                }
            }

            // =================================================================
            // MACRO DAY MODE DISPATCHER (L0)
            // =================================================================
            if (!sdui.showcaseMode && sdui.dayMode == DayMode.REST_MODE) {
                item(key = "live-rest-mode", contentType = "rest-mode") {
                    RestModeView(dateTitle, { model.homeSetDayMode("EMPTY_EXPLORE") }, { model.homeSetDayMode("ACTIVE_TIMELINE") })
                }
            } else if (!sdui.showcaseMode && sdui.dayModeOverride == "EMPTY_EXPLORE") {
                item(key = "live-empty-explore", contentType = "empty-explore") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("当前没有可用的漫游路线。", color = AuraColors.TextSecondary)
                        TextButton(onClick = { model.homeSetDayMode("ACTIVE_TIMELINE") }) { Text("返回日程") }
                    }
                }
            } else if (!sdui.showcaseMode) {
                homeAgendaItems(
                    agenda = agenda,
                    now = now,
                    historyExpanded = liveHistoryExpanded,
                    onToggleHistory = { liveHistoryExpanded = !liveHistoryExpanded },
                    onDetail = { activeDetailId = it.id },
                    onDraft = { title, at -> model.openEditor(EditorDraft(title, type = "schedule", occurredAt = at?.toInstant()?.toString())) },
                    onDismiss = triggerMistDismiss,
                    onReminder = model::homeDismissReminder,
                    homeContext = localContext,
                    onPlace = { placeEventId = it.id },
                    onEstimate = { from, to -> model.homeEstimateWalk(from, to) },
                    estimating = model.busy,
                    onOpenAlertSheet = { alertSheetCardId = it },
                    onOpenGapSheet = { gapSheetCardId = it },
                    onShift = { item ->
                        val source = events.find { it.eventId == item.card.sourceEventId }
                        if (source != null && item.card.sourceWorkId == null) {
                            model.edit(source)
                            model.editor?.let { it.draft = it.draft.copy(occurredAt = item.start(now.zone)?.plusMinutes(30)?.toInstant()?.toString()) }
                        } else activeDetailId = item.card.id
                    },
                )
            } else when (sdui.dayMode) {
                DayMode.EMPTY_EXPLORE -> item(key = "showcase-empty-explore", contentType = "empty-explore") {
                    EmptyExploreView(
                        state = sdui,
                        onToggleWeather = {
                            model.homeSetWeather(if (sdui.weatherContext.mode == "sunny") "rainy" else "sunny")
                        },
                        onAdopt = {
                            fxColor = AuraColors.Explore
                            fxVapor = false
                            fxKey += 1
                            model.homeAdoptExplore()
                        },
                        onCycle = { model.homeCycleExplore() },
                        onRest = { model.homeSetDayMode("REST_MODE") },
                        onLoadShowcase = { model.homeSimulate("load_showcase") }
                    )
                }

                DayMode.REST_MODE -> item(key = "showcase-rest-mode", contentType = "rest-mode") {
                    RestModeView(
                        dateTitle = dateTitle,
                        onWakeExplore = { model.homeSetDayMode("EMPTY_EXPLORE") },
                        onRestoreTimeline = {
                            if (sdui.events.isEmpty()) model.homeSimulate("load_showcase")
                            else model.homeSetDayMode("ACTIVE_TIMELINE")
                        }
                    )
                }

                DayMode.ACTIVE_TIMELINE -> activeTimelineItems(
                    state = sdui,
                    countdownSec = sdui.focusAt?.let { java.time.Duration.between(sdui.simulatedAt?.let(Instant::parse) ?: now.toInstant(), Instant.parse(it)).seconds.coerceAtLeast(0).toInt() }
                        ?: if (sdui.timelineIds == null) 2 * 3600 + 14 * 60 else 0,
                    archivedExpanded = archivedExpanded,
                    onToggleArchived = { archivedExpanded = !archivedExpanded },
                    onOpenDetail = { activeDetailId = it },
                    onDismissReminder = { model.homeDismissReminder(it) },
                    onResolveConflict = { model.homeResolveConflict(it) },
                    onOpenGapSheet = { gapSheetCardId = it },
                    onOpenAlertSheet = { alertSheetCardId = it },
                    onVaporizeCard = triggerMistDismiss,
                )
            }

            if (session?.endpoint == "offline") {
                item(key = "offline-hint", contentType = "footer") {
                    Text(
                        "当前为离线体验，线索保存在本机。",
                        color = AuraColors.TextSecondary,
                        fontSize = 11.5.sp
                    )
                }
            }

            item(key = "home-bottom-spacer", contentType = "spacer") {
                Spacer(Modifier.height(16.dp))
            }
        }

        // Particle Burst / Vaporization Overlay
        ParticleBurstOverlay(burstKey = fxKey, color = fxColor, vaporMode = fxVapor)
    }

    // L1 · Fluid Detail Sheet
    if (activeDetailCard != null && !sdui.showcaseMode) {
        val entry = (agenda.today + agenda.later + agenda.unscheduled).find { it.card.id == activeDetailCard.id }
        val place = localContext?.places?.get(activeDetailCard.id)
        val card = entry?.card ?: activeDetailCard.withSelectedVenue(place)
        val source = events.find { it.eventId == card.sourceEventId }
        val endLabel = entry?.takeIf { it.clock != null }?.let { item ->
            item.end?.let { end ->
                val format = if (end.toLocalDate() == item.date) "HH:mm" else "M月d日 HH:mm"
                end.format(DateTimeFormatter.ofPattern(format))
            }
        }
        val timeLabel = endLabel?.let { "${card.time}–$it" } ?: card.time
        val dateLabel = listOfNotNull(entry?.date?.format(DateTimeFormatter.ofPattern("M月d日")), timeLabel).joinToString(" ")
        SourceDetailSheet(card, dateLabel, { activeDetailId = null },
            onEdit = source?.let { { activeDetailId = null; model.edit(it) } },
            onAgent = card.sourceWorkId?.takeIf { session?.endpoint != "offline" }?.let { workId -> {
                activeDetailId = null
                model.selectAgentWork(workId, card.sourceTaskId)
                onAgent()
            } },
            onConfirm = { model.homeConfirmCard(card.id) },
            onComplete = { model.homeCompleteCard(card.id); activeDetailId = null },
            onDismiss = { triggerMistDismiss(card.id); activeDetailId = null },
            place = place,
            venueResults = venueResults,
            onVenueRetry = recommendationAccount?.takeIf { venueQuery != null }?.let { { venueAttempt++ } },
            onChooseVenue = recommendationAccount?.takeIf { venueQuery != null && !model.busy }?.let {
                { placeId -> model.homeSetPlace(card.id, placeId) }
            },
            onPlace = localContext?.takeIf { card.lifecycleStage != LifecycleStage.ARCHIVED }?.let {
                { activeDetailId = null; placeEventId = card.id }
            },
            deepLinks = detailDeepLinks,
            onToast = { model.message = it })
    } else if (activeDetailCard != null) {
        val header = detailWire?.optJSONObject("header")
        val noPlans = detailWire?.let { it.optString("lifecycleStage") == "PROPOSAL" && it.isNull("stickyDock") } == true
        if (noPlans) {
            AlertDialog(onDismissRequest = { activeDetailId = null }, title = { Text(activeDetailCard.title) },
                text = { Text("当前条件下暂无可确认方案。") },
                confirmButton = { TextButton(onClick = { activeDetailId = null }) { Text("返回") } })
        } else
        AuraDetailModalSheet(
            card = if (header != null) activeDetailCard.copy(title = header.optString("title", activeDetailCard.title),
                subtitle = header.optString("subtitle", activeDetailCard.subtitle)) else activeDetailCard,
            friends = sdui.diningFriends,
            onDismiss = { activeDetailId = null },
            onSelectPlan = { idx -> model.homeSelectPlan(activeDetailCard.id, idx) },
            onConfirmCard = {
                fxColor = auraPalette(activeDetailCard.themeKey).accent
                fxVapor = false
                fxKey += 1
                model.homeConfirmCard(activeDetailCard.id)
            },
            onToggleChecklist = { idx -> model.homeToggleChecklist(activeDetailCard.id, idx) },
            onToggleNote = { idx -> model.homeToggleNote(activeDetailCard.id, idx) },
            onVaporizeMisjudgment = { triggerMistDismiss(activeDetailCard.id) },
            onOpenSourceClue = { evId ->
                events.find { it.eventId == evId }?.let { model.edit(it) }
            },
            onOpenAgent = onAgent,
            deepLinks = detailDeepLinks,
            onToast = { model.message = it }
        )
    } else if (activeDetailId != null) {
        val archived = sdui.archivedEvents.find { it.id == activeDetailId }
        if (archived != null) AlertDialog(onDismissRequest = { activeDetailId = null },
            title = { Text(archived.title) }, text = { Text(detailWire?.optJSONObject("header")?.optString("subtitle") ?: archived.summary) },
            confirmButton = { TextButton(onClick = { activeDetailId = null }) { Text("关闭") } })
    }

    if (localContext != null && showCityDialog) {
        HomeCityDialog(localContext, onSelect = { city ->
            showCityDialog = false
            model.homeSelectCity(city.code)
        }, onDismiss = { showCityDialog = false })
    }
    val placeCard = sdui.findCard(placeEventId)
    val account = session?.accountKey
    if (localContext != null && placeCard != null && account != null) {
        HomePlaceDialog(localContext.cities, homeCity, localContext.places[placeCard.id],
            suggested = placeCard.scheduleDetails?.place ?:
                placeCard.sourceFacts().firstOrNull { it.first == "地点" }?.second.orEmpty(),
            search = { city, query ->
                HomePlaceResults.fromJson(model.repository.searchHomePlaces(account, city.code, query))
            },
            onSelect = { choice ->
                placeEventId = null
                model.homeSetPlace(placeCard.id, choice?.id)
            },
            onDismiss = { placeEventId = null })
    }

    // Mini Bottom Sheet: Gap Suggestion
    sdui.findCard(gapSheetCardId)?.let { card ->
        GapSuggestionSheet(
            afterCard = card,
            onDismiss = { gapSheetCardId = null },
            onInsertSpot = { spot -> model.homeInsertGapSpot(card.id, spot) },
            onToast = { model.message = it },
        )
    }

    // Mini Bottom Sheet: Alert Plan B
    sdui.findCard(alertSheetCardId)?.let { card ->
        AlertPlanBSheet(
            card = card,
            onDismiss = { alertSheetCardId = null },
            onApplyChoice = { choice -> model.homeApplyPlanB(card.id, choice) },
            onApplyOption = { option -> model.homeApplyPlanBOption(card.id, option) },
        )
    }

    // AuraFlow Director & SDUI JSON Protocol Sheet
    if (showDirector && sdui.showcaseMode) {
        AuraDirectorSheet(
            state = sdui,
            activeDetailId = activeDetailId,
            onDismiss = { showDirector = false },
            onSetDayMode = { model.homeSetDayMode(it) },
            onSetWeather = { model.homeSetWeather(it) },
            onSimulate = { scenario ->
                if (scenario == "sms_ticket") {
                    fxColor = AuraColors.Travel
                    fxVapor = false
                    fxKey += 1
                }
                model.homeSimulate(scenario)
            },
            onToast = { model.message = it }
        )
    }
}

@Composable
private fun ActionGlassChip(
    label: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    accent: Color,
    enabled: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Row(
        modifier = modifier
            .then(
                if (enabled) Modifier.shadow(
                    elevation = 4.dp,
                    shape = CircleShape,
                    clip = false,
                    ambientColor = AuraColors.SakuraShadow,
                    spotColor = AuraColors.SakuraShadow,
                ) else Modifier
            )
            .clip(CircleShape)
            .background(if (enabled) AuraColors.CardSolidTop else AuraColors.Tint)
            .border(1.4.dp, if (enabled) AuraColors.Hairline else AuraColors.Hairline.copy(alpha = 0.65f), CircleShape)
            .clickable(enabled = enabled, onClick = onClick)
            .heightIn(min = 42.dp).padding(horizontal = 13.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        Icon(icon, null, tint = if (enabled) accent else AuraColors.TextMuted, modifier = Modifier.size(15.dp))
        Text(label, color = if (enabled) accent else AuraColors.TextMuted, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
    }
}

private fun LazyListScope.activeTimelineItems(
    state: AuraFlowState,
    countdownSec: Int,
    archivedExpanded: Boolean,
    onToggleArchived: () -> Unit,
    onOpenDetail: (String) -> Unit,
    onDismissReminder: (String) -> Unit,
    onResolveConflict: (String) -> Unit,
    onOpenGapSheet: (String) -> Unit,
    onOpenAlertSheet: (String) -> Unit,
    onVaporizeCard: (String) -> Unit
) {
    // 1. Auto-Collapsed Archived Pill (Stage D)
    if (state.archivedEvents.isNotEmpty()) {
        item(key = "showcase-archived", contentType = "archived") {
            val firstArch = state.archivedEvents.first()
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(16.dp))
                        .background(AuraColors.CardSolidTop)
                        .border(1.dp, AuraColors.Hairline, RoundedCornerShape(16.dp))
                        .clickable(onClick = onToggleArchived)
                        .padding(horizontal = 14.dp, vertical = 9.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.weight(1f)) {
                        Box(Modifier.size(6.dp).clip(CircleShape).background(AuraColors.TextMuted))
                        Text(
                            "已完成 ${state.archivedEvents.size} 项日程 · ${firstArch.time} ${firstArch.title}",
                            color = AuraColors.TextSecondary,
                            fontSize = 11.5.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                    Text(if (archivedExpanded) "▴" else "▾", color = AuraColors.TextSecondary, fontSize = 12.sp)
                }
                if (archivedExpanded) {
                    state.archivedEvents.forEach { arch ->
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(16.dp))
                                .background(AuraColors.CardSolidTop)
                                .border(1.dp, AuraColors.Hairline, RoundedCornerShape(16.dp))
                                .clickable { onOpenDetail(arch.id) }
                                .padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                Text("${arch.time} - ${arch.endTime}", color = AuraColors.TextMuted, fontSize = 10.sp, fontFamily = FontFamily.SansSerif)
                                Text("已完成", color = AuraColors.TextMuted, fontSize = 10.sp, fontFamily = FontFamily.SansSerif)
                            }
                            Text(arch.summary, color = AuraColors.TextSecondary, fontSize = 11.5.sp, lineHeight = 17.sp)
                        }
                    }
                    state.dailyFootprint?.let { fp ->
                        Text("✦ $fp", color = AuraColors.TextMuted, fontSize = 10.5.sp, modifier = Modifier.padding(horizontal = 6.dp))
                    }
                }
            }
        }
    }

    // 2. NOW · Focus Card (Top Center)
    val focus = if (state.timelineIds != null) state.findCard(state.focusId)
        else state.events.find { it.id == "evt_travel_outbound" } ?: state.events.firstOrNull()
    if (focus != null) {
        item(key = "showcase-focus-${focus.id}", contentType = "focus-card") {
            val focusPalette = auraPalette(focus.themeKey)
            val focusConfirmed = focus.lifecycleStage == LifecycleStage.CONFIRMED
            val focusBg = remember { Brush.linearGradient(listOf(AuraColors.CardNowTop, AuraColors.CardNowBottom)) }
            val progressBrush = remember(focusPalette) { Brush.horizontalGradient(listOf(focusPalette.accent, focusPalette.alt)) }
            val infinite = rememberInfiniteTransition(label = "nowBreathe")
            val glowAlpha by infinite.animateFloat(
                initialValue = 0.28f,
                targetValue = 0.62f,
                animationSpec = infiniteRepeatable(tween(2100), RepeatMode.Reverse),
                label = "nowGlow"
            )
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("此刻焦点", color = AuraColors.TextSecondary, fontSize = 10.sp, fontFamily = FontFamily.SansSerif)
                    Text(
                        if (focusConfirmed) "查看详情" else "查看方案",
                        color = focusPalette.accent,
                        fontSize = 10.sp,
                        fontFamily = FontFamily.SansSerif
                    )
                }
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(24.dp))
                        .background(focusBg)
                        .border(1.dp, focusPalette.accent.copy(alpha = glowAlpha), RoundedCornerShape(24.dp))
                        .clickable { onOpenDetail(focus.id) }
                        .padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Top) {
                        Column(Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(focus.time, color = focusPalette.accent, fontSize = 12.sp, fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.SemiBold)
                                Text("·", color = AuraColors.TextMuted)
                                Text(
                                    when {
                                        state.focusInProgress -> "进行中"
                                        focusConfirmed -> "已确认"
                                        else -> "待确认"
                                    },
                                    color = AuraColors.TextSecondary,
                                    fontSize = 11.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                            Spacer(Modifier.height(3.dp))
                            Text(focus.title, color = AuraColors.TextPrimary, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(focus.subtitle, color = AuraColors.TextSecondary, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        Spacer(Modifier.width(10.dp))
                        Column(horizontalAlignment = Alignment.End) {
                            Text(
                                formatCountdownHms(countdownSec),
                                color = focusPalette.accent,
                                fontSize = 13.5.sp,
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.Bold
                            )
                            Text(if (state.focusInProgress) "后结束" else "后开始", color = AuraColors.TextSecondary, fontSize = 10.sp)
                        }
                    }
                    if (state.focusProgress > 0f) {
                        Box(Modifier.fillMaxWidth().height(4.dp).clip(CircleShape).background(AuraColors.Tint)) {
                            Box(
                                Modifier
                                    .fillMaxHeight()
                                    .fillMaxWidth(state.focusProgress.coerceIn(0f, 1f))
                                    .clip(CircleShape)
                                    .background(progressBrush)
                            )
                        }
                    }
                }
            }
        }
    }

    // 3. Luminous Vertical Timeline + 4 Dynamic Connector States
    val timeline = (state.timelineIds?.mapNotNull(state::findCard) ?: state.events).distinctBy { it.id }
    item(key = "showcase-timeline-header", contentType = "section-header") {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("今日日程", color = AuraColors.TextSecondary, fontSize = 10.sp, fontFamily = FontFamily.SansSerif)
            Text("点击卡片展开 · 虚框左滑雾化", color = AuraColors.TextMuted, fontSize = 10.sp)
        }
    }

    itemsIndexed(
        items = timeline,
        key = { _, ev -> "showcase-${ev.id}" },
        contentType = { _, _ -> "timeline-node" },
    ) { index, ev ->
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            TimelineCardNode(
                card = ev,
                onClick = { onOpenDetail(ev.id) },
                onDismissReminder = { onDismissReminder(ev.id) },
                onVaporize = { onVaporizeCard(ev.id) }
            )

            // Dynamic Connector Line to Next Node
            ev.connectorToNext?.takeIf { index < timeline.lastIndex && state.events.indexOf(ev) + 1 == state.events.indexOf(timeline[index + 1]) }?.let { conn ->
                TimelineConnectorRow(
                    connector = conn,
                    onResolveConflict = { onResolveConflict(ev.id) },
                    onOpenGap = { onOpenGapSheet(ev.id) },
                    onOpenAlert = { onOpenAlertSheet(ev.id) }
                )
            }
        }
    }

    // 4. Cross-Day Relay Anchor (Bottom of Timeline)
    state.crossDayRelay?.let { relay ->
        item(key = "showcase-relay-${relay.id}", contentType = "relay") {
            val relayConfirmed = relay.lifecycleStage == LifecycleStage.CONFIRMED
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(18.dp))
                    .background(if (relayConfirmed) AuraColors.Travel.copy(alpha = 0.10f) else AuraColors.CardSolidTop)
                    .then(
                        if (relayConfirmed) Modifier.border(1.dp, AuraColors.Travel.copy(alpha = 0.4f), RoundedCornerShape(18.dp))
                        else Modifier.dashedBorder(1.dp, AuraColors.HairlineStrong, 18.dp)
                    )
                    .clickable { onOpenDetail(relay.id) }
                    .padding(horizontal = 14.dp, vertical = 11.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.weight(1f)) {
                    Box(Modifier.size(8.dp).clip(CircleShape).background(if (relayConfirmed) AuraColors.Travel else AuraColors.TextSecondary))
                    Text(
                        "${relay.time.substringBefore(' ')}返程 · ${relay.title.substringBefore('·').trim()} · ${if (relayConfirmed) relay.subtitle else "未订票（提前48h唤醒）"}",
                        color = AuraColors.TextSecondary,
                        fontSize = 11.5.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
                Spacer(Modifier.width(8.dp))
                Text(if (relayConfirmed) "查看 ↗" else "选票 →", color = AuraColors.Travel, fontSize = 10.5.sp, fontFamily = FontFamily.SansSerif)
            }
        }
    }
}

@Composable
internal fun TimelineCardNode(
    card: AuraCard,
    onClick: () -> Unit,
    onDismissReminder: () -> Unit,
    onVaporize: () -> Unit,
    connectToNext: Boolean = false,
    hasSelectedVenue: Boolean = false,
) {
    val palette = auraPalette(card.themeKey)
    val isConfirmed = card.lifecycleStage == LifecycleStage.CONFIRMED
    val swipeable = card.isMisjudgment || !isConfirmed
    var swipeTargetX by remember(card.id) { mutableFloatStateOf(0f) }
    val swipeOffsetX by animateFloatAsState(
        targetValue = swipeTargetX,
        animationSpec = spring(stiffness = Spring.StiffnessMediumLow),
        label = "cardSwipeX",
    )
    // Only animate dashed-border breathing on proposal cards; confirmed cards consume 0 animation frames.
    val pulseAlpha = if (!isConfirmed) {
        val infinite = rememberInfiniteTransition(label = "propPulse")
        infinite.animateFloat(
            initialValue = 0.42f,
            targetValue = 0.85f,
            animationSpec = infiniteRepeatable(tween(1600), RepeatMode.Reverse),
            label = "dashedAlpha"
        ).value
    } else 1f

    val solidBrush = remember { Brush.linearGradient(listOf(AuraColors.CardSolidTop, AuraColors.CardSolidBottom)) }
    val proposalBrush = remember(palette.accent) {
        Brush.linearGradient(listOf(palette.accent.copy(alpha = 0.09f), AuraColors.CardSolidTop))
    }

    Row(modifier = Modifier.fillMaxWidth().drawBehind {
        if (connectToNext) drawLine(AuraColors.HairlineStrong, Offset(54.dp.toPx(), 24.dp.toPx()),
            Offset(54.dp.toPx(), size.height + 36.dp.toPx()), strokeWidth = 1.5.dp.toPx())
    }, verticalAlignment = Alignment.Top) {
        Row(Modifier.width(67.dp).padding(top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(card.time, modifier = Modifier.width(48.dp), color = AuraColors.TextSecondary,
                fontSize = 11.sp, fontWeight = FontWeight.SemiBold, maxLines = 1,
                overflow = TextOverflow.Ellipsis)
            Box(
                modifier = Modifier
                    .size(11.dp)
                    .clip(CircleShape)
                    .background(palette.accent)
                    .border(2.dp, AuraColors.ScreenBg, CircleShape)
            )
        }

        Column(modifier = Modifier.weight(1f)) {
            val cardShape = remember { RoundedCornerShape(22.dp) }
            val dragFrac = (-swipeOffsetX / 240f).coerceIn(0f, 1f)
            val cardModifier = Modifier
                .testTag("home-card-${card.id}")
                .fillMaxWidth()
                .graphicsLayer {
                    translationX = swipeOffsetX
                    alpha = 1f - dragFrac * 0.72f
                    val scale = 1f - dragFrac * 0.05f
                    scaleX = scale
                    scaleY = scale
                    rotationZ = -dragFrac * 2.2f
                }
                .then(
                    if (isConfirmed) Modifier.shadow(
                        elevation = 5.dp,
                        shape = cardShape,
                        clip = false,
                        ambientColor = AuraColors.SakuraShadow,
                        spotColor = AuraColors.SakuraShadow,
                    ) else Modifier
                )
                .clip(cardShape)
                .then(
                    if (isConfirmed) {
                        Modifier
                            .background(solidBrush)
                            .border(1.5.dp, AuraColors.Hairline, cardShape)
                    } else {
                        Modifier
                            .background(proposalBrush)
                            .dashedBorder(1.4.dp, palette.accent.copy(alpha = pulseAlpha * .72f), 22.dp)
                    }
                )
                .then(
                    if (swipeable) {
                        Modifier.pointerInput(card.id) {
                            detectHorizontalDragGestures(
                                onDragEnd = {
                                    if (swipeTargetX < -140f) {
                                        swipeTargetX = 0f
                                        onVaporize()
                                    } else {
                                        swipeTargetX = 0f
                                    }
                                },
                                onDragCancel = { swipeTargetX = 0f },
                                onHorizontalDrag = { change, amount ->
                                    if (amount < 0f || swipeTargetX < 0f) {
                                        change.consume()
                                        swipeTargetX = (swipeTargetX + amount).coerceIn(-260f, 0f)
                                    }
                                }
                            )
                        }
                    } else Modifier
                )
                .clickable(onClick = onClick)
                .padding(horizontal = 14.dp, vertical = 12.dp)

            Row(
                modifier = cardModifier,
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Surface(color = palette.accent.copy(alpha = .09f), shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.padding(end = 8.dp).size(31.dp)) {
                    Box(contentAlignment = Alignment.Center) {
                        val icon = when (card.category) {
                            AuraCategory.TRAVEL -> Icons.Outlined.Train
                            AuraCategory.DINING -> Icons.Outlined.Restaurant
                            AuraCategory.SHOPPING -> Icons.Outlined.ShoppingBag
                            AuraCategory.EXPLORE -> Icons.Outlined.Explore
                            else -> Icons.Outlined.EventNote
                        }
                        Icon(icon, null, tint = palette.accent, modifier = Modifier.size(17.dp))
                    }
                }
                Column(Modifier.weight(1f)) {
                    Text(card.title, color = AuraColors.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.height(2.dp))
                    Text(card.subtitle, color = AuraColors.TextSecondary, fontSize = 11.5.sp,
                        maxLines = if (hasSelectedVenue && card.scheduleDetails?.recommendation != null) 2 else 1,
                        overflow = TextOverflow.Ellipsis)
                    val preparationCount = card.scheduleDetails?.preparations?.size ?: 0
                    if (preparationCount > 0) {
                        Text("$preparationCount 项准备", color = palette.accent, fontSize = 11.sp,
                            modifier = Modifier.padding(top = 4.dp))
                    }
                    card.scheduleDetails?.recommendation?.let { query ->
                        val label = when {
                            hasSelectedVenue -> "已选地点"
                            query.isHotel -> "查看住宿推荐"
                            else -> "查看用餐推荐"
                        }
                        Text(label, color = palette.accent,
                            fontSize = 11.sp, modifier = Modifier.padding(top = 4.dp))
                    }
                }

                Spacer(Modifier.width(8.dp))
                when {
                    card.category == AuraCategory.SHOPPING && card.checklist.isNotEmpty() -> {
                        val done = card.checklist.count { it.done }
                        ProgressRingBadge(done.toFloat() / card.checklist.size, "$done/${card.checklist.size}", palette.accent, 30.dp)
                    }
                    card.isMisjudgment -> {
                        Box(
                            modifier = Modifier
                                .clip(CircleShape)
                                .background(AuraColors.Explore.copy(alpha = 0.22f))
                                .border(1.dp, AuraColors.Explore.copy(alpha = 0.5f), CircleShape)
                                .clickable(onClick = onVaporize)
                                .padding(horizontal = 9.dp, vertical = 4.dp)
                        ) {
                            Text("移除", color = AuraColors.Explore, fontSize = 10.sp, fontWeight = FontWeight.Medium)
                        }
                    }
                    else -> {
                        Box(
                            modifier = Modifier
                                .clip(CircleShape)
                                .background(palette.accent.copy(alpha = if (isConfirmed) 0.14f else 0.18f))
                                .border(1.dp, palette.accent.copy(alpha = if (isConfirmed) 0.32f else 0.48f), CircleShape)
                                .padding(horizontal = 9.dp, vertical = 4.dp)
                        ) {
                            Text(card.badge, color = palette.accent, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            }

            // Stage B · Parasitic Pre-Trip Reminder Strip (only on confirmed cards, dismissible)
            if (isConfirmed && card.reminderStrip != null && !card.reminderStrip.dismissed) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 10.dp)
                        .clip(RoundedCornerShape(bottomStart = 14.dp, bottomEnd = 14.dp))
                        .background(AuraColors.Tint)
                        .border(1.dp, AuraColors.Hairline, RoundedCornerShape(bottomStart = 14.dp, bottomEnd = 14.dp))
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        "✦ ${card.reminderStrip.text}",
                        color = AuraColors.TextSecondary,
                        fontSize = 10.5.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f)
                    )
                    Text(
                        "×",
                        color = AuraColors.TextSecondary,
                        fontSize = 14.sp,
                        modifier = Modifier.clickable(onClick = onDismissReminder).padding(start = 8.dp)
                    )
                }
            }
        }
    }
}

@Composable
internal fun TimelineConnectorRow(
    connector: ConnectorInfo,
    onResolveConflict: () -> Unit,
    onOpenGap: () -> Unit,
    onOpenAlert: () -> Unit
) {
    val dashEffect = remember { PathEffect.dashPathEffect(floatArrayOf(7f, 5f)) }
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        // Vertical glowing rail segment
        val railColor = when (connector.connectorState) {
            ConnectorState.ALERT_PULSE -> AuraColors.Alert
            ConnectorState.CONFLICT_DASHED -> AuraColors.Dining
            ConnectorState.GAP_SUGGESTION -> AuraColors.Explore
            ConnectorState.NORMAL_SOLID -> AuraColors.Shopping.copy(alpha = 0.55f)
        }
        Box(
            modifier = Modifier.width(20.dp).height(30.dp),
            contentAlignment = Alignment.Center
        ) {
            Canvas(Modifier.width(4.dp).fillMaxHeight()) {
                val effect = if (connector.connectorState in listOf(ConnectorState.CONFLICT_DASHED, ConnectorState.ALERT_PULSE)) {
                    dashEffect
                } else null
                drawLine(
                    color = railColor,
                    start = Offset(size.width / 2f, 0f),
                    end = Offset(size.width / 2f, size.height),
                    strokeWidth = 2.dp.toPx(),
                    pathEffect = effect
                )
            }
        }

        when (connector.connectorState) {
            ConnectorState.GAP_SUGGESTION -> {
                Box(
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(AuraColors.Explore.copy(alpha = 0.14f))
                        .border(1.dp, AuraColors.Explore.copy(alpha = 0.45f), CircleShape)
                        .clickable(onClick = onOpenGap)
                        .padding(horizontal = 12.dp, vertical = 5.dp)
                ) {
                    Text(connector.label, color = AuraColors.Explore, fontSize = 10.5.sp)
                }
            }

            ConnectorState.CONFLICT_DASHED -> {
                Row(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(14.dp))
                        .background(AuraColors.Dining.copy(alpha = 0.11f))
                        .border(1.dp, AuraColors.Dining.copy(alpha = 0.45f), RoundedCornerShape(14.dp))
                        .padding(horizontal = 11.dp, vertical = 7.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("⚡ ${connector.label}", color = AuraColors.ExploreGold, fontSize = 11.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.width(8.dp))
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .background(AuraColors.Dining)
                            .clickable(onClick = onResolveConflict)
                            .padding(horizontal = 9.dp, vertical = 4.dp)
                    ) {
                        Text(connector.actionLabel ?: "一键顺延 30m", color = Color.White, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            ConnectorState.ALERT_PULSE -> {
                val infinite = rememberInfiniteTransition(label = "alertPulse")
                val borderAlpha by infinite.animateFloat(0.45f, 0.98f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "aAlpha")
                Row(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(14.dp))
                        .background(AuraColors.Alert.copy(alpha = 0.15f))
                        .border(1.2.dp, AuraColors.Alert.copy(alpha = borderAlpha), RoundedCornerShape(14.dp))
                        .clickable(onClick = onOpenAlert)
                        .padding(horizontal = 11.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("🚨 ${connector.label}", color = AuraColors.Alert, fontSize = 11.sp, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                    Spacer(Modifier.width(8.dp))
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .background(AuraColors.Alert)
                            .padding(horizontal = 8.dp, vertical = 3.dp)
                    ) {
                        Text("B 计划", color = AuraColors.TextPrimary, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            ConnectorState.NORMAL_SOLID -> {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(start = 4.dp)) {
                    Box(Modifier.size(4.dp).clip(CircleShape).background(AuraColors.Shopping.copy(alpha = 0.7f)))
                    Text(connector.label.ifBlank { "衔接充裕" }, color = AuraColors.TextMuted, fontSize = 10.sp)
                }
            }
        }
    }
}

@Composable
private fun EmptyExploreView(
    state: AuraFlowState,
    onToggleWeather: () -> Unit,
    onAdopt: () -> Unit,
    onCycle: () -> Unit,
    onRest: () -> Unit,
    onLoadShowcase: () -> Unit
) {
    val w = state.weatherContext
    val preset = state.activeExplorePreset

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("今日无日程 · 已为你生成附近漫游灵感", color = AuraColors.Explore, fontSize = 12.sp)
            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(AuraColors.Tint)
                    .border(1.dp, AuraColors.HairlineStrong, CircleShape)
                    .clickable(onClick = onToggleWeather)
                    .padding(horizontal = 10.dp, vertical = 4.dp)
            ) {
                Text(if (w.mode == "sunny") "☀ 21°C" else "🌧 15°C", color = AuraColors.TextPrimary, fontSize = 11.sp)
            }
        }

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(28.dp))
                .background(
                    Brush.linearGradient(
                        listOf(AuraColors.Explore.copy(alpha = 0.18f), AuraColors.CardNowTop, AuraColors.ExploreGold.copy(alpha = 0.14f))
                    )
                )
                .border(1.dp, AuraColors.Explore.copy(alpha = 0.45f), RoundedCornerShape(28.dp))
                .padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(AuraColors.Explore.copy(alpha = 0.22f))
                        .border(1.dp, AuraColors.Explore.copy(alpha = 0.45f), CircleShape)
                        .padding(horizontal = 9.dp, vertical = 4.dp)
                ) {
                    Text("附近灵感 · ${preset.tag}", color = AuraColors.Explore, fontSize = 10.sp, fontFamily = FontFamily.SansSerif)
                }
                Text(preset.duration, color = AuraColors.ExploreGold, fontSize = 10.5.sp, fontFamily = FontFamily.SansSerif)
            }

            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(preset.title, color = AuraColors.TextPrimary, fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
                Text("结合当前「${w.label}」与机主静谧偏好生成", color = AuraColors.TextSecondary, fontSize = 12.sp)
            }

            HorizontalDivider(color = AuraColors.Hairline)

            // 3-stop route preview
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                preset.stops.forEachIndexed { idx, s ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Box(
                            Modifier
                                .padding(top = 5.dp)
                                .size(9.dp)
                                .clip(CircleShape)
                                .background(if (idx == preset.stops.lastIndex) AuraColors.ExploreGold else AuraColors.Explore)
                        )
                        Column(Modifier.weight(1f)) {
                            Text(s.name, color = AuraColors.TextPrimary, fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                            Text(s.note, color = AuraColors.TextSecondary, fontSize = 11.sp)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(s.time, color = AuraColors.Explore, fontSize = 11.sp, fontFamily = FontFamily.SansSerif)
                            Text(s.dist, color = AuraColors.TextMuted, fontSize = 10.sp)
                        }
                    }
                }
            }

            // 3 Interactive Action Buttons
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .background(Brush.horizontalGradient(listOf(AuraColors.Explore, AuraColors.Explore, AuraColors.ExploreGold)))
                    .clickable(onClick = onAdopt)
                    .padding(vertical = 12.dp),
                contentAlignment = Alignment.Center
            ) {
                Text("就去这 · 采纳上轴 ✦", color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Bold)
            }

            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(13.dp))
                        .background(AuraColors.Tint)
                        .border(1.dp, AuraColors.Hairline, RoundedCornerShape(13.dp))
                        .clickable(onClick = onCycle)
                        .padding(vertical = 10.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Text("换一批灵感 ↻", color = AuraColors.TextPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                }
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(13.dp))
                        .background(AuraColors.CardSolidTop)
                        .border(1.dp, AuraColors.Hairline, RoundedCornerShape(13.dp))
                        .clickable(onClick = onRest)
                        .padding(vertical = 10.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Text("今日宜放空", color = AuraColors.TextSecondary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                }
            }
        }

        Text(
            "点击上方天气胶囊对比晴天户外 / 雨天室内路线，或点此载入全场景示例",
            color = AuraColors.TextMuted,
            fontSize = 11.sp,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().clickable(onClick = onLoadShowcase)
        )
    }
}

@Composable
private fun RestModeView(
    dateTitle: String,
    onWakeExplore: () -> Unit,
    onRestoreTimeline: () -> Unit
) {
    val infinite = rememberInfiniteTransition(label = "restHalo")
    val scale by infinite.animateFloat(0.9f, 1.12f, infiniteRepeatable(tween(2800), RepeatMode.Reverse), label = "haloScale")
    val alpha by infinite.animateFloat(0.35f, 0.78f, infiniteRepeatable(tween(2800), RepeatMode.Reverse), label = "haloAlpha")

    Column(
        modifier = Modifier.fillMaxWidth().padding(vertical = 32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
    Box(modifier = Modifier.size(150.dp), contentAlignment = Alignment.Center) {
        Box(
            Modifier
                .fillMaxSize()
                .graphicsLayer {
                    scaleX = scale
                    scaleY = scale
                    this.alpha = alpha
                }
                .drawWithCache {
                    val haloBrush = Brush.radialGradient(listOf(AuraColors.Office.copy(alpha = 0.34f), Color.Transparent))
                    onDrawBehind {
                        drawCircle(brush = haloBrush, radius = size.minDimension * 0.5f)
                    }
                }
        )
            Box(
                modifier = Modifier
                    .size(104.dp)
                    .clip(CircleShape)
                    .background(AuraColors.CardSolidTop)
                    .border(1.5.dp, AuraColors.Hairline, CircleShape),
                contentAlignment = Alignment.Center
            ) {
                AuraMascotCanvas(
                    state = MascotState.SLEEPING,
                    accent = AuraColors.SakuraBright,
                    alt = AuraColors.SakuraPetal,
                    modifier = Modifier.size(84.dp),
                )
            }
    }
        Text("$dateTitle · 休息", color = AuraColors.TextSecondary, fontSize = 10.sp, fontFamily = FontFamily.SansSerif)
        Text("今日宜放空", color = AuraColors.TextPrimary, fontSize = 21.sp, fontWeight = FontWeight.Medium)
        Text(
            "灵枢已静默守候中，非紧急消息将自动归档，不打扰你的独处时光。",
            color = AuraColors.TextSecondary,
            fontSize = 12.sp,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(horizontal = 24.dp)
        )
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(AuraColors.Tint)
                    .border(1.dp, AuraColors.HairlineStrong, CircleShape)
                    .clickable(onClick = onWakeExplore)
                    .padding(horizontal = 16.dp, vertical = 10.dp)
            ) {
                Text("唤醒出去逛逛 ✦", color = AuraColors.TextPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
            }
            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(AuraColors.CardSolidTop)
                    .border(1.dp, AuraColors.Hairline, CircleShape)
                    .clickable(onClick = onRestoreTimeline)
                    .padding(horizontal = 16.dp, vertical = 10.dp)
            ) {
                Text("返回示例日程", color = AuraColors.TextSecondary, fontSize = 12.sp)
            }
        }
    }
}

private val DashedBorderPathEffect = PathEffect.dashPathEffect(floatArrayOf(14f, 10f), 0f)

private fun Modifier.dashedBorder(strokeWidth: androidx.compose.ui.unit.Dp, color: Color, cornerRadius: androidx.compose.ui.unit.Dp): Modifier =
    drawWithCache {
        val stroke = Stroke(
            width = strokeWidth.toPx(),
            pathEffect = DashedBorderPathEffect
        )
        val radius = CornerRadius(cornerRadius.toPx())
        onDrawBehind {
            drawRoundRect(
                color = color,
                style = stroke,
                cornerRadius = radius
            )
        }
    }
