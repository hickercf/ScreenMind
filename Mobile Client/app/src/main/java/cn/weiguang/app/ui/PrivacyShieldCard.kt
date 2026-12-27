package cn.weiguang.app.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import cn.weiguang.app.AppViewModel
import cn.weiguang.app.capture.CaptureRuntime
import cn.weiguang.app.ui.home.AuraColors
import com.chronocapsule.privacy.PiiType

/**
 * 「端侧隐私护盾」旗舰卡片：
 * 1. 端侧脱敏实时统计（手机号 / 身份证 / 银行卡 / 验证码 / 密码，0 张原图上传）
 * 2. 一键系统权限状态与直达开启（聊天采集无障碍 / 通知 / 定位 / 日历）
 * 3. 负反馈自适应防误判学习面板（同步 /api/v1/home/learning-stats 并支持一键重置）
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PrivacyShieldCard(
    model: AppViewModel,
    onRequestCalendar: (() -> Unit)? = null,
    onRequestLocation: (() -> Unit)? = null,
    onRequestNotification: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val session by model.session.collectAsStateWithLifecycle()
    val privacyStats by model.privacyStats.collectAsStateWithLifecycle()
    val captureStatus by CaptureRuntime.status.collectAsStateWithLifecycle()
    val learning = model.learningStats

    LaunchedEffect(session?.accountKey) {
        model.refreshLearningStats()
    }

    val calendarGranted = ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALENDAR) == PackageManager.PERMISSION_GRANTED
    val locationGranted = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
    val notificationGranted = Build.VERSION.SDK_INT < 33 ||
        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
    val accessibilityGranted = captureStatus.connected

    val colors = MaterialTheme.colorScheme
    val isLight = colors.background.luminance() > 0.5f
    val shieldMint = AuraColors.Shopping
    val shieldMintBright = AuraColors.ShoppingAlt
    val heroShape = RoundedCornerShape(22.dp)

    WorkspaceCard(accent = true, modifier = modifier.testTag("privacy-shield-card")) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = if (isLight) Color(0xFFE7FAF1) else shieldMint.copy(alpha = 0.22f),
                contentColor = if (isLight) shieldMint else shieldMintBright,
                border = BorderStroke(1.2.dp, shieldMintBright.copy(alpha = 0.45f)),
            ) {
                Box(Modifier.size(44.dp), contentAlignment = Alignment.Center) {
                    Icon(Icons.Outlined.VerifiedUser, contentDescription = null, modifier = Modifier.size(22.dp))
                }
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("端侧隐私护盾", style = MaterialTheme.typography.titleLarge)
                Note("端侧脱敏后再入库 · 原图永不离开手机")
            }
            Surface(
                shape = CircleShape,
                color = if (isLight) Color(0xFFE7FAF1) else shieldMint.copy(alpha = 0.22f),
                border = BorderStroke(1.dp, shieldMintBright.copy(alpha = 0.48f)),
            ) {
                Text(
                    text = "🌸 0 原图上传",
                    color = if (isLight) shieldMint else shieldMintBright,
                    fontSize = 10.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.5.dp),
                )
            }
        }

        // Live on-device PII redaction hero counter
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(heroShape)
                .background(
                    Brush.linearGradient(
                        if (isLight) listOf(Color(0xFFFFF0F6), Color(0xFFEDFBF4))
                        else listOf(colors.surfaceContainer, shieldMint.copy(alpha = 0.14f))
                    )
                )
                .border(1.4.dp, if (isLight) AuraColors.Hairline else shieldMintBright.copy(alpha = 0.35f), heroShape)
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(
                text = "已本地拦截脱敏 ${privacyStats.totalMasked} 条敏感信息 · 0 张原图上传",
                style = MaterialTheme.typography.titleMedium,
                color = colors.onSurface,
                fontWeight = FontWeight.SemiBold,
            )
            Note("累计本机处理 ${privacyStats.screensProcessed} 屏 OCR，自动放行车次、日期、价格与人数")
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                PiiType.values().forEach { type ->
                    val count = privacyStats.countOf(type)
                    Surface(
                        shape = CircleShape,
                        color = if (count > 0) (if (isLight) Color(0xFFE7FAF1) else shieldMint.copy(alpha = 0.24f)) else colors.surface,
                        border = BorderStroke(
                            1.dp,
                            if (count > 0) shieldMintBright.copy(alpha = 0.55f) else colors.outlineVariant,
                        ),
                    ) {
                        Text(
                            text = "${type.label} $count",
                            color = if (count > 0) (if (isLight) shieldMint else shieldMintBright) else colors.onSurfaceVariant,
                            fontSize = 11.sp,
                            fontWeight = if (count > 0) FontWeight.SemiBold else FontWeight.Medium,
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.5.dp),
                        )
                    }
                }
            }
        }

        // 1-Click Permission Overview
        HorizontalDivider(color = colors.outlineVariant.copy(alpha = 0.55f), thickness = 0.5.dp)
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("一键权限总览", style = MaterialTheme.typography.titleMedium)
            TextButton(
                onClick = {
                    context.startActivity(
                        Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))
                    )
                },
                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
            ) {
                Text("系统权限页")
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            PermissionStatusRow(
                icon = Icons.Outlined.AccessibilityNew,
                title = "聊天采集无障碍",
                detail = if (accessibilityGranted) "已连接，仅在手动授权事项时采集" else "未开启，可在悬浮窗随时暂停",
                granted = accessibilityGranted,
                onAction = { context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) },
            )
            PermissionStatusRow(
                icon = Icons.Outlined.Notifications,
                title = "提醒与手表转发通知",
                detail = if (notificationGranted) "已开启日程预警与穿戴转发" else "开启后可推送行前与突发预警",
                granted = notificationGranted,
                onAction = {
                    if (onRequestNotification != null) onRequestNotification()
                    else context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}")))
                },
            )
            PermissionStatusRow(
                icon = Icons.Outlined.LocationOn,
                title = "大致位置（一次采样）",
                detail = if (locationGranted) "已授权，用于附近路线与步行估算" else "不追踪后台轨迹，仅手动触发采样",
                granted = locationGranted,
                onAction = {
                    if (onRequestLocation != null) onRequestLocation()
                    else context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}")))
                },
            )
            PermissionStatusRow(
                icon = Icons.Outlined.CalendarMonth,
                title = "系统日历读取",
                detail = if (calendarGranted) "已授权，可导入未来七天日程" else "授权后支持一键导入与冲突检测",
                granted = calendarGranted,
                onAction = {
                    if (onRequestCalendar != null) onRequestCalendar()
                    else context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}")))
                },
            )
        }

        // Adaptive Negative-Feedback Learning Stats (synced with /api/v1/home/learning-stats)
        HorizontalDivider(color = colors.outlineVariant.copy(alpha = 0.55f), thickness = 0.5.dp)
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Icon(Icons.Outlined.Psychology, contentDescription = null, tint = colors.primary, modifier = Modifier.size(18.dp))
                Text("防误判自适应学习", style = MaterialTheme.typography.titleMedium)
            }
            if (session?.endpoint != "offline") {
                IconButton(
                    onClick = { model.refreshLearningStats() },
                    enabled = !model.busy,
                    modifier = Modifier.size(32.dp),
                ) {
                    Icon(Icons.Outlined.Refresh, contentDescription = "刷新学习统计", modifier = Modifier.size(17.dp))
                }
            }
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            LearningStatPill("已纠正误判", "${learning.totalDismissed} 次", colors.primary, Modifier.weight(1f))
            LearningStatPill("抑制模式", "${learning.suppressedPatternsCount} 条", AuraColors.Explore, Modifier.weight(1f))
            LearningStatPill("精准度增益", "+${learning.precisionGainPct}%", if (isLight) shieldMint else shieldMintBright, Modifier.weight(1f))
        }
        if (learning.rules.isNotEmpty()) {
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                learning.rules.take(6).forEach { rule ->
                    Surface(
                        shape = CircleShape,
                        color = colors.surfaceContainer,
                        border = BorderStroke(0.5.dp, colors.outlineVariant.copy(alpha = 0.7f)),
                    ) {
                        Text(
                            text = "${rule.pattern} · 命中 ${rule.hits}",
                            style = MaterialTheme.typography.labelSmall,
                            color = colors.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                        )
                    }
                }
            }
        } else {
            Note("在首页对疑似玩笑/闲聊卡片向左滑动雾化后，系统会自动记录并收敛该类噪音权重。")
        }
        if (learning.totalDismissed > 0 || learning.suppressedPatternsCount > 0) {
            TextButton(
                onClick = { model.resetLearningStats() },
                enabled = !model.busy,
                contentPadding = PaddingValues(horizontal = 4.dp, vertical = 2.dp),
            ) {
                Text("重置自适应学习权重", color = colors.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun PermissionStatusRow(
    icon: ImageVector,
    title: String,
    detail: String,
    granted: Boolean,
    onAction: () -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val isLight = colors.background.luminance() > 0.5f
    val statusColor = if (granted) (if (isLight) AuraColors.Shopping else AuraColors.ShoppingAlt) else colors.primary
    val rowShape = RoundedCornerShape(18.dp)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(rowShape)
            .background(colors.surfaceContainerLow)
            .border(1.2.dp, colors.outlineVariant, rowShape)
            .clickable(onClick = onAction)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(icon, contentDescription = null, tint = statusColor, modifier = Modifier.size(20.dp))
        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = colors.onSurface)
            Text(detail, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Surface(
            shape = CircleShape,
            color = statusColor.copy(alpha = 0.14f),
            border = BorderStroke(1.dp, statusColor.copy(alpha = 0.42f)),
        ) {
            Text(
                text = if (granted) "已开启" else "一键开启",
                color = statusColor,
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.5.dp),
            )
        }
    }
}

@Composable
private fun LearningStatPill(label: String, value: String, accent: Color, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    val pillShape = RoundedCornerShape(16.dp)
    Column(
        modifier = modifier
            .clip(pillShape)
            .background(colors.surfaceContainerLow)
            .border(1.2.dp, accent.copy(alpha = 0.30f), pillShape)
            .padding(horizontal = 10.dp, vertical = 9.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text(value, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = accent, maxLines = 1)
        Text(label, style = MaterialTheme.typography.labelSmall, color = colors.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}
