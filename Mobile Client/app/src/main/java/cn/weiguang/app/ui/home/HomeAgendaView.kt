package cn.weiguang.app.ui.home

import cn.weiguang.app.data.clueDisplayText

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Checklist
import androidx.compose.material.icons.outlined.NearMe
import androidx.compose.material.icons.outlined.Place
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.weiguang.app.home.*
import java.time.Duration
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

private val alertWords = Regex("延误|暴雨|停运|闭店|歇业|台风|预警")
private val dayFormat = DateTimeFormatter.ofPattern("M月d日")

/**
 * 60fps LazyColumn-backed live agenda renderer with stable item keys, live ALERT_PULSE / GAP_SUGGESTION
 * connectors, and cached gradients.
 */
internal fun LazyListScope.homeAgendaItems(
    agenda: HomeAgenda,
    now: ZonedDateTime,
    historyExpanded: Boolean,
    onToggleHistory: () -> Unit,
    onDetail: (AuraCard) -> Unit,
    onDraft: (String, ZonedDateTime?) -> Unit,
    onDismiss: (String) -> Unit,
    onReminder: (String) -> Unit,
    onShift: (AgendaEntry) -> Unit,
    onOpenAlertSheet: (String) -> Unit,
    onOpenGapSheet: (String) -> Unit,
    homeContext: HomeLocalContext?,
    onPlace: (AuraCard) -> Unit,
    onEstimate: (String, String) -> Unit,
    estimating: Boolean,
) {
    if (agenda.past.isNotEmpty()) {
        item(key = "agenda-past-toggle", contentType = "past-toggle") {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                TextButton(onClick = onToggleHistory) {
                    Text("今日回顾 · ${agenda.past.size} 项  ${if (historyExpanded) "▴" else "▾"}", color = AuraColors.TextSecondary)
                }
                if (historyExpanded) {
                    agenda.past.forEach {
                        Text("${it.time}  ${it.title} · ${it.summary}", color = AuraColors.TextSecondary, fontSize = 13.sp)
                    }
                }
            }
        }
    }

    val first = agenda.today.firstOrNull { it.clock != null } ?: agenda.today.firstOrNull()
    if (first != null) {
        item(key = "agenda-focus-${first.card.id}", contentType = "focus-card") {
            val accent = AuraColors.Rose
            val shape = remember { RoundedCornerShape(26.dp) }
            val focusBrush = remember { Brush.linearGradient(listOf(AuraColors.CardNowTop, AuraColors.CardNowBottom)) }
            Column(
                Modifier.fillMaxWidth()
                    .shadow(
                        elevation = 7.dp,
                        shape = shape,
                        clip = false,
                        ambientColor = AuraColors.SakuraShadow,
                        spotColor = AuraColors.SakuraShadow,
                    )
                    .clip(shape)
                    .background(focusBrush)
                    .border(1.5.dp, AuraColors.HairlineStrong, shape)
                    .clickable { onDetail(first.card) }
                    .padding(20.dp).testTag("home-focus"),
                verticalArrangement = Arrangement.spacedBy(9.dp)
            ) {
                val seconds = first.start(now.zone)?.let { Duration.between(now, it).seconds }
                val remaining = first.end?.let { Duration.between(now, it).seconds }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("此刻焦点", color = accent, fontSize = 13.sp)
                    Text(when {
                        first.card.allDay -> "全天"
                        seconds == null -> "时间待定"
                        seconds <= 0 && remaining != null && remaining > 0 ->
                            "进行中 · ${(remaining + 59) / 60} 分钟后结束"
                        seconds <= 0 -> "现在开始"
                        else -> "距开始 ${(seconds + 59) / 60} 分钟"
                    }, color = accent, fontSize = 13.sp)
                }
                Text(first.card.title, color = AuraColors.TextPrimary, fontSize = 23.sp, fontWeight = FontWeight.SemiBold)
                Text("${first.card.time}  ·  ${first.card.subtitle}  ·  ${first.card.badge}", color = AuraColors.TextSecondary, fontSize = 13.sp)
                val duration = first.start(now.zone)?.let { start -> first.end?.let { Duration.between(start, it).seconds } }
                if (seconds != null && seconds <= 0 && remaining != null && duration != null && duration > 0) {
                    LinearProgressIndicator(
                        progress = { (1f - remaining.toFloat() / duration).coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(8.dp)),
                        color = accent,
                        trackColor = AuraColors.CardSolidTop,
                    )
                }
            }
        }
    }

    if (agenda.today.isNotEmpty()) {
        item(key = "agenda-today-header", contentType = "section-header") {
            Text("今日时间轴", color = AuraColors.TextPrimary, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
        }
        itemsIndexed(
            items = agenda.today,
            key = { _, item -> "today-${item.card.id}" },
            contentType = { _, _ -> "timeline-node" },
        ) { index, item ->
            val next = agenda.today.getOrNull(index + 1)
            val card = item.card
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                TimelineCardNode(
                    card = card,
                    onClick = { onDetail(card) },
                    onDismissReminder = { onReminder(card.id) },
                    onVaporize = { onDismiss(card.id) },
                    connectToNext = next != null,
                    hasSelectedVenue = homeContext?.places?.containsKey(card.id) == true,
                )
                val conn = card.connectorToNext
                if (conn?.connectorState == ConnectorState.ALERT_PULSE) {
                    TimelineConnectorRow(
                        connector = conn,
                        onResolveConflict = { onShift(next ?: item) },
                        onOpenGap = { onOpenGapSheet(card.id) },
                        onOpenAlert = { onOpenAlertSheet(card.id) },
                    )
                } else if (alertWords.containsMatchIn(card.originalText)) {
                    TextButton(onClick = { onOpenAlertSheet(card.id) }) {
                        Text("线索提示行程有变动 · 查看 B 计划", color = AuraColors.Alert)
                    }
                }
                val start = item.end ?: item.start(now.zone)
                val nextStart = next?.start(now.zone)
                if (start != null && next != null && nextStart != null) {
                    val gap = Duration.between(start, nextStart).toMinutes()
                    val commute = homeContext?.commutes?.firstOrNull { it.from == card.id && it.to == next.card.id }
                    if (commute != null && gap >= 0) {
                        when (commute.status) {
                            "available" -> {
                                val minutes = commute.routeMinutes
                                val remaining = commute.remainingMinutes
                                val buffer = commute.bufferMinutes
                                if (minutes != null && remaining != null && buffer != null) {
                                    val suffix = if (remaining < 0) "还差 ${-remaining} 分钟"
                                        else "还剩 $remaining 分钟"
                                    val label = "步行约 $minutes 分钟 · 留 $buffer 分钟缓冲，$suffix"
                                    if (remaining < 0) TextButton(onClick = { onShift(next) }) {
                                        Text(label, color = AuraColors.ExploreGold)
                                    } else Text(label, color = AuraColors.TextSecondary, fontSize = 12.sp)
                                }
                            }
                            "place_needed" -> {
                                val target = if (homeContext?.places?.containsKey(card.id) == true) next.card else card
                                TextButton(onClick = { onPlace(target) }, enabled = !estimating) {
                                    Text("补充地点，估算步行", color = AuraColors.Explore)
                                }
                            }
                            "not_loaded", "unavailable", "empty" -> TextButton(
                                onClick = { onEstimate(card.id, next.card.id) }, enabled = !estimating
                            ) {
                                Text(when (commute.status) {
                                    "unavailable" -> "步行估算暂不可用 · 重试"
                                    "empty" -> "暂未找到步行路线 · 重试"
                                    else -> "估算步行时间"
                                }, color = AuraColors.Explore)
                            }
                            "time_needed" -> Text("结束时间待确认", color = AuraColors.TextSecondary, fontSize = 12.sp)
                        }
                    }
                    if (conn?.connectorState == ConnectorState.GAP_SUGGESTION && conn.gapSpots.isNotEmpty()) {
                        TimelineConnectorRow(
                            connector = conn,
                            onResolveConflict = { onShift(next) },
                            onOpenGap = { onOpenGapSheet(card.id) },
                            onOpenAlert = { onOpenAlertSheet(card.id) },
                        )
                    } else if (gap > 180) {
                        TextButton(onClick = {
                            if (conn?.gapSpots?.isNotEmpty() == true) onOpenGapSheet(card.id)
                            else onDraft("", start.plusMinutes(gap / 2))
                        }) {
                            Text("空档 ${gap / 60} 小时 ${gap % 60} 分 · 添加安排", color = AuraColors.Explore)
                        }
                    } else if (gap < 0 || (gap < 50 && commute == null)) {
                        TextButton(onClick = { onShift(next) }) {
                            Text(if (gap < 0) "重叠 ${-gap} 分钟 · 调整下一项" else "相隔 $gap 分钟 · 调整下一项", color = AuraColors.ExploreGold)
                        }
                    }
                }
            }
        }
    }

    agenda.later.groupBy { it.date }.forEach { (date, entries) ->
        item(key = "later-header-${date?.toString() ?: "unknown"}", contentType = "section-header") {
            Text("${date?.format(dayFormat)} · 后续日程", color = AuraColors.TextSecondary, fontSize = 13.sp)
        }
        itemsIndexed(
            items = entries,
            key = { _, item -> "later-${item.card.id}" },
            contentType = { _, _ -> "timeline-node" },
        ) { _, item ->
            val card = item.card
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                TimelineCardNode(
                    card = card,
                    onClick = { onDetail(card) },
                    onDismissReminder = { onReminder(card.id) },
                    onVaporize = { onDismiss(card.id) },
                    connectToNext = false,
                    hasSelectedVenue = homeContext?.places?.containsKey(card.id) == true,
                )
                card.connectorToNext?.takeIf { it.connectorState == ConnectorState.ALERT_PULSE }?.let { conn ->
                    TimelineConnectorRow(
                        connector = conn,
                        onResolveConflict = { onShift(item) },
                        onOpenGap = { onOpenGapSheet(card.id) },
                        onOpenAlert = { onOpenAlertSheet(card.id) },
                    )
                }
            }
        }
    }

    if (agenda.unscheduled.isNotEmpty()) {
        item(key = "unscheduled-header", contentType = "section-header") {
            Text("时间待确认", color = AuraColors.TextSecondary, fontSize = 13.sp)
        }
        itemsIndexed(
            items = agenda.unscheduled,
            key = { _, item -> "unscheduled-${item.card.id}" },
            contentType = { _, _ -> "timeline-node" },
        ) { _, item ->
            val card = item.card
            TimelineCardNode(
                card = card,
                onClick = { onDetail(card) },
                onDismissReminder = { onReminder(card.id) },
                onVaporize = { onDismiss(card.id) },
                connectToNext = false,
                hasSelectedVenue = homeContext?.places?.containsKey(card.id) == true,
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun SourceDetailSheet(card: AuraCard, dateLabel: String, onClose: () -> Unit, onEdit: (() -> Unit)?,
                              onAgent: (() -> Unit)?, onConfirm: () -> Unit, onComplete: () -> Unit, onDismiss: () -> Unit,
                              place: HomePlace? = null, onPlace: (() -> Unit)? = null,
                              venueResults: ScheduleVenueResults? = null, onVenueRetry: (() -> Unit)? = null,
                              onChooseVenue: ((String) -> Unit)? = null,
                              deepLinks: List<AuraDeepLink> = emptyList(),
                              onToast: (String) -> Unit = {}) {
    val context = LocalContext.current
    val palette = auraPalette(card.themeKey)
    val schedule = card.scheduleDetails
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = schedule != null)
    val category = when (schedule?.kind) {
        "departure", "arrival" -> "出行"
        "visit" -> "参观"
        "dining" -> "用餐"
        "lodging" -> "住宿"
        else -> if (schedule == null) palette.label else "日程"
    }
    ModalBottomSheet(onDismissRequest = onClose, sheetState = sheetState,
        containerColor = AuraColors.SheetBg, contentColor = AuraColors.TextPrimary) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 22.dp).padding(bottom = 28.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("$category · ${card.badge}", color = palette.accent, fontSize = 13.sp)
            Text(card.title, fontWeight = FontWeight.SemiBold, fontSize = 22.sp)
            if (schedule == null) {
                Text(listOf(dateLabel, card.subtitle).filter { it.isNotBlank() }.joinToString(" · "), color = AuraColors.TextSecondary)
            } else {
                ScheduleOverview(schedule, dateLabel, palette.accent)
            }
            if (place != null) {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (schedule?.recommendation != null) {
                        Text("已选地点", color = palette.accent, fontSize = 12.sp)
                    }
                    Text(place.name, color = AuraColors.TextPrimary, fontSize = 14.sp)
                    if (place.address.isNotBlank()) {
                        Text(place.address, color = AuraColors.TextSecondary, fontSize = 12.sp)
                    }
                }
            }
            // Real 1-tap Android intents: AMap navigation (androidamap:// -> geo: -> Web) + native Calendar insert
            AuraDeepLinkActionRow(
                card = card,
                navName = place?.name ?: schedule?.place ?: schedule?.destination ?: schedule?.recommendation?.near,
                navAddress = place?.address.orEmpty(),
                extraLinks = (card.deepLinks + deepLinks).distinctBy { it.type + it.uri },
                accent = palette.accent,
                onToast = onToast,
            )
            schedule?.recommendation?.let { query ->
                VenueRecommendations(query, venueResults, place?.id, onVenueRetry, onChooseVenue, palette.accent, onToast)
            }
            val facts = remember(card.category, card.originalText) { card.sourceFacts() }
            if (facts.isNotEmpty()) {
                Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp))
                    .background(palette.accent.copy(alpha = .10f)).padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    facts.forEach { (label, value) ->
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            Text(label, color = palette.accent, fontSize = 13.sp)
                            Text(value, color = AuraColors.TextPrimary, fontSize = 14.sp)
                        }
                    }
                }
            }
            if (onPlace != null) TextButton(onClick = onPlace) {
                Text(if (place == null) "选择日程地点" else "更换地点")
            }
            if (card.originalText.isNotBlank()) {
                HorizontalDivider(color = AuraColors.Hairline)
                Text("原始线索", color = palette.accent, fontSize = 12.sp)
                Text(clueDisplayText(card.originalText))
            }
            if (schedule == null) card.notes.forEach { Text(it.text, color = AuraColors.TextSecondary) }
            if (onAgent != null) Button(onClick = onAgent) { Text(if (card.sourceTaskId != null) "处理关联任务" else "查看云端事项") }
            else if (card.lifecycleStage == LifecycleStage.PROPOSAL) Button(onClick = onConfirm) { Text("确认这项安排") }
            else if (card.lifecycleStage == LifecycleStage.CONFIRMED) Button(onClick = onComplete) { Text("标记完成") }
            if (onEdit != null) OutlinedButton(onClick = onEdit) { Text("核对或修改线索", color = palette.accent) }
            if (card.lifecycleStage == LifecycleStage.PROPOSAL) TextButton(onClick = onDismiss) { Text("从首页移除", color = AuraColors.TextSecondary) }
        }
    }
}

@Composable
private fun VenueRecommendations(query: ScheduleVenueQuery, results: ScheduleVenueResults?, selected: String?,
                                 onRetry: (() -> Unit)?, onChoose: ((String) -> Unit)?, accent: Color,
                                 onToast: (String) -> Unit = {}) {
    val context = LocalContext.current
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(if (query.isHotel) "住宿推荐" else "用餐推荐", fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
        Text(query.requirements.joinToString(" · "), fontSize = 13.sp, color = AuraColors.TextSecondary)
        if (results == null) {
            Text(if (onRetry == null) "联网后可查看推荐" else "正在查询附近地点…",
                color = AuraColors.TextSecondary, fontSize = 13.sp)
        } else {
            results.message?.let {
                Text(it, color = AuraColors.TextSecondary, fontSize = 13.sp)
                if (onRetry != null) TextButton(onClick = onRetry) { Text("重新查询") }
            }
            if (results.notice.isNotBlank()) {
                Text(results.notice, color = AuraColors.TextSecondary, fontSize = 12.sp)
            }
            results.options.forEach { item ->
                val picked = selected == item.id
                val shape = RoundedCornerShape(16.dp)
                Column(Modifier.fillMaxWidth().clip(shape).border(1.dp, if (picked) accent.copy(alpha = 0.55f) else AuraColors.Hairline, shape).padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(item.name, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                    if (item.reasons.isNotEmpty()) Text(item.reasons.joinToString(" · "), color = accent, fontSize = 13.sp)
                    if (item.address.isNotBlank()) Text(item.address, color = AuraColors.TextSecondary, fontSize = 12.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        if (picked) Text("已设为地点", color = accent, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        else if (onChoose != null) TextButton(onClick = { onChoose(item.id) }) { Text("设为地点") }
                        TextButton(onClick = { onToast(AuraDeepLinks.openAmapNavigation(context, item.name, item.address)) }) {
                            Icon(Icons.Outlined.NearMe, null, modifier = Modifier.size(15.dp), tint = AuraColors.Travel)
                            Spacer(Modifier.width(4.dp))
                            Text("高德导航", color = AuraColors.Travel)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ScheduleOverview(details: ScheduleCardDetails, dateLabel: String, accent: Color) {
    val background = accent.copy(alpha = .08f)
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(background).padding(14.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(Icons.Outlined.Schedule, null, tint = accent)
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(dateLabel, color = AuraColors.TextPrimary, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
            details.workTitle?.let { Text(it, color = AuraColors.TextSecondary, fontSize = 12.sp) }
        }
    }
    val route = details.route
    val place = details.place?.takeUnless { it in route }
    if (route.isNotEmpty() || place != null || details.service != null) {
        Column(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).border(1.dp, AuraColors.Hairline, RoundedCornerShape(16.dp))
                .padding(14.dp), verticalArrangement = Arrangement.spacedBy(9.dp)
        ) {
            if (route.size == 2) {
                Text("路线", color = accent, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                Column {
                    route.forEachIndexed { index, stop ->
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.size(8.dp).clip(CircleShape).background(accent))
                            Text(if (index == 0) "出发" else "抵达", color = AuraColors.TextSecondary, fontSize = 12.sp)
                            Text(stop, color = AuraColors.TextPrimary, fontSize = 15.sp, modifier = Modifier.weight(1f))
                        }
                        if (index == 0) Spacer(Modifier.padding(start = 3.dp).width(2.dp).height(13.dp).background(accent.copy(alpha = .35f)))
                    }
                }
            }
            val singlePlace = place ?: route.singleOrNull()
            if (singlePlace != null) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Outlined.Place, null, tint = accent, modifier = Modifier.size(18.dp))
                    Text(singlePlace, color = AuraColors.TextPrimary, fontSize = 15.sp)
                }
            }
            details.service?.let { Text("班次  $it", color = AuraColors.TextSecondary, fontSize = 13.sp) }
        }
    }
    if (details.preparations.isNotEmpty()) {
        ScheduleList("准备事项", details.preparations, accent, checklist = true)
    }
    if (details.notes.isNotEmpty()) ScheduleList("备注", details.notes, accent)
    if (details.following.isNotEmpty()) ScheduleList("安排在这些事项之前", details.following, accent)
}

@Composable
private fun ScheduleList(title: String, items: List<String>, accent: Color, checklist: Boolean = false) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title, color = accent, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
        for (item in items) {
            Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.Top) {
                if (checklist) Icon(Icons.Outlined.Checklist, null, tint = accent, modifier = Modifier.size(17.dp))
                else Box(Modifier.padding(top = 7.dp).size(5.dp).clip(CircleShape).background(accent))
                Text(item, color = AuraColors.TextPrimary, fontSize = 14.sp, modifier = Modifier.weight(1f))
            }
        }
    }
}
