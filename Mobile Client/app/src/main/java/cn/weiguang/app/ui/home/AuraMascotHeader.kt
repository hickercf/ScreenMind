package cn.weiguang.app.ui.home

import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.weiguang.app.data.LocalPrivacyStats
import cn.weiguang.app.home.MascotState
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * AuraFlow 动态小助手头部（支持 4 种实时感知状态：SLEEPING / LISTENING / THINKING / ALERTING）。
 * 全部画笔、路径与渐变更新均使用 remember 缓存，动画位移/缩放通过 graphicsLayer 在 GPU 层完成。
 */
@Composable
fun AuraMascotHeader(
    state: MascotState,
    title: String,
    detail: String,
    privacyStats: LocalPrivacyStats,
    onAlertClick: (() -> Unit)? = null,
    onPrivacyClick: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val targetAccent = when (state) {
        MascotState.SLEEPING -> AuraColors.Office
        MascotState.LISTENING -> AuraColors.Travel
        MascotState.THINKING -> AuraColors.Rose
        MascotState.ALERTING -> AuraColors.Alert
    }
    val targetAlt = when (state) {
        MascotState.SLEEPING -> AuraColors.Explore
        MascotState.LISTENING -> AuraColors.Shopping
        MascotState.THINKING -> AuraColors.Explore
        MascotState.ALERTING -> AuraColors.Dining
    }
    val accent by animateColorAsState(targetAccent, tween(450), label = "mascotAccent")
    val alt by animateColorAsState(targetAlt, tween(450), label = "mascotAlt")

    val statusBadge = when (state) {
        MascotState.SLEEPING -> "静默守候"
        MascotState.LISTENING -> "端侧感知中"
        MascotState.THINKING -> "云端推理中"
        MascotState.ALERTING -> "行程预警"
    }

    val shape = RoundedCornerShape(26.dp)
    val cardGradient = remember(accent) {
        Brush.linearGradient(
            listOf(
                AuraColors.CardNowTop,
                AuraColors.CardSolidTop,
                accent.copy(alpha = 0.08f),
            )
        )
    }

    Column(
        modifier = modifier
            .fillMaxWidth()
            .testTag("aura-mascot-header")
            .clip(shape)
            .background(cardGradient)
            .border(
                width = if (state == MascotState.ALERTING) 1.25.dp else 1.dp,
                color = if (state == MascotState.ALERTING) AuraColors.Alert.copy(alpha = 0.55f) else AuraColors.HairlineStrong,
                shape = shape,
            )
            .then(if (state == MascotState.ALERTING && onAlertClick != null) Modifier.clickable(onClick = onAlertClick) else Modifier)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            AuraMascotCanvas(
                state = state,
                accent = accent,
                alt = alt,
                modifier = Modifier.size(66.dp),
            )

            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(7.dp),
                ) {
                    Text(
                        text = title,
                        color = AuraColors.TextPrimary,
                        fontSize = 15.5.sp,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    Box(
                        modifier = Modifier
                            .clip(CircleShape)
                            .background(accent.copy(alpha = 0.14f))
                            .border(0.75.dp, accent.copy(alpha = 0.36f), CircleShape)
                            .padding(horizontal = 7.dp, vertical = 2.dp),
                    ) {
                        Text(
                            text = statusBadge,
                            color = accent,
                            fontSize = 9.5.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
                Text(
                    text = detail,
                    color = AuraColors.TextSecondary,
                    fontSize = 12.sp,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    lineHeight = 17.sp,
                )
            }
        }

        // Compact On-Device Privacy Shield strip
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(AuraColors.Shopping.copy(alpha = 0.08f))
                .border(0.75.dp, AuraColors.Shopping.copy(alpha = 0.24f), RoundedCornerShape(12.dp))
                .then(if (onPrivacyClick != null) Modifier.clickable(onClick = onPrivacyClick) else Modifier)
                .padding(horizontal = 10.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Icon(
                imageVector = Icons.Outlined.VerifiedUser,
                contentDescription = "端侧隐私护盾",
                tint = AuraColors.Shopping,
                modifier = Modifier.size(14.dp),
            )
            Text(
                text = "端侧护盾 · 已本地拦截脱敏 ${privacyStats.totalMasked} 条敏感信息 · 0 张原图上传",
                color = AuraColors.Shopping,
                fontSize = 10.5.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

@Composable
fun AuraMascotCanvas(
    state: MascotState,
    accent: Color,
    alt: Color,
    modifier: Modifier = Modifier,
) {
    val density = LocalDensity.current
    val infinite = rememberInfiniteTransition(label = "auraMascot")
    val phase by infinite.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(
                durationMillis = when (state) {
                    MascotState.SLEEPING -> 3000
                    MascotState.LISTENING -> 2100
                    MascotState.THINKING -> 1800
                    MascotState.ALERTING -> 1100
                },
                easing = LinearEasing,
            ),
            repeatMode = RepeatMode.Restart,
        ),
        label = "mascotPhase",
    )
    val breathe by infinite.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(
                durationMillis = if (state == MascotState.ALERTING) 650 else 1900,
                easing = FastOutSlowInEasing,
            ),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "mascotBreathe",
    )

    val zzzPaint = remember(density) {
        Paint().apply {
            isAntiAlias = true
            typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
            textAlign = Paint.Align.CENTER
            textSize = with(density) { 9.5.sp.toPx() }
        }
    }
    val strokeThin = remember(density) { Stroke(width = with(density) { 1.8.dp.toPx() }, cap = StrokeCap.Round) }
    val strokeOrbit = remember(density) { Stroke(width = with(density) { 2.4.dp.toPx() }, cap = StrokeCap.Round) }
    val strokeRipple = remember(density) { Stroke(width = with(density) { 1.5.dp.toPx() }) }

    val bobPx = with(density) {
        when (state) {
            MascotState.SLEEPING -> (breathe - 0.5f) * 2.5.dp.toPx()
            MascotState.LISTENING -> -breathe * 3.dp.toPx()
            MascotState.THINKING -> (breathe - 0.5f) * 4.dp.toPx()
            MascotState.ALERTING -> -breathe * 2.dp.toPx()
        }
    }
    val scaleFactor = when (state) {
        MascotState.SLEEPING -> 0.96f + breathe * 0.06f
        MascotState.ALERTING -> 0.97f + breathe * 0.08f
        else -> 1f
    }

    Box(modifier = modifier, contentAlignment = Alignment.Center) {
        Canvas(
            modifier = Modifier
                .fillMaxSize()
                .graphicsLayer {
                    translationY = bobPx
                    scaleX = scaleFactor
                    scaleY = scaleFactor
                },
        ) {
            val w = size.width
            val h = size.height
            val cx = w * 0.5f
            val cy = h * 0.54f
            val orbR = size.minDimension * 0.30f

            // Soft outer aura halo
            drawCircle(
                color = accent.copy(alpha = 0.14f + 0.10f * breathe),
                radius = orbR * (1.42f + 0.12f * breathe),
                center = Offset(cx, cy),
            )

            when (state) {
                MascotState.LISTENING -> {
                    // Expanding concentric aurora ripples
                    for (i in 0 until 3) {
                        val p = (phase + i * 0.33f) % 1f
                        val r = orbR * (1.05f + p * 0.68f)
                        drawCircle(
                            color = (if (i % 2 == 0) accent else alt).copy(alpha = (1f - p) * 0.65f),
                            radius = r,
                            center = Offset(cx, cy),
                            style = strokeRipple,
                        )
                    }
                }

                MascotState.THINKING -> {
                    // Two luminous orbiting arcs + micro satellite sparkles
                    val orbitR = orbR * 1.38f
                    val arcTopLeft = Offset(cx - orbitR, cy - orbitR)
                    val arcSize = Size(orbitR * 2f, orbitR * 2f)
                    val angle1 = phase * 360f
                    val angle2 = -phase * 360f + 120f
                    drawArc(
                        color = accent.copy(alpha = 0.85f),
                        startAngle = angle1,
                        sweepAngle = 105f,
                        useCenter = false,
                        topLeft = arcTopLeft,
                        size = arcSize,
                        style = strokeOrbit,
                    )
                    drawArc(
                        color = alt.copy(alpha = 0.72f),
                        startAngle = angle2,
                        sweepAngle = 78f,
                        useCenter = false,
                        topLeft = arcTopLeft,
                        size = arcSize,
                        style = strokeThin,
                    )
                    val rad = (angle1 + 105f) * PI.toFloat() / 180f
                    val dot = Offset(cx + cos(rad) * orbitR, cy + sin(rad) * orbitR)
                    drawCircle(Color.White, 2.8.dp.toPx(), dot)
                    drawCircle(accent, 1.8.dp.toPx(), dot)
                }

                MascotState.ALERTING -> {
                    // Crimson-amber pulsing beacon rings
                    val r1 = orbR * (1.16f + phase * 0.56f)
                    drawCircle(
                        color = AuraColors.Alert.copy(alpha = (1f - phase) * 0.85f),
                        radius = r1,
                        center = Offset(cx, cy),
                        style = strokeOrbit,
                    )
                    val r2 = orbR * (1.16f + ((phase + 0.5f) % 1f) * 0.56f)
                    drawCircle(
                        color = AuraColors.Dining.copy(alpha = (1f - ((phase + 0.5f) % 1f)) * 0.65f),
                        radius = r2,
                        center = Offset(cx, cy),
                        style = strokeRipple,
                    )
                }

                MascotState.SLEEPING -> {
                    // Subtle resting ring
                    drawCircle(
                        color = accent.copy(alpha = 0.22f),
                        radius = orbR * 1.24f,
                        center = Offset(cx, cy),
                        style = strokeRipple,
                    )
                }
            }

            // Core companion orb (layered solid + top highlight for crisp 60fps without per-frame shaders)
            drawCircle(color = accent, radius = orbR, center = Offset(cx, cy))
            drawCircle(
                color = alt.copy(alpha = 0.35f),
                radius = orbR * 0.84f,
                center = Offset(cx + orbR * 0.14f, cy + orbR * 0.14f),
            )
            drawCircle(
                color = Color.White.copy(alpha = 0.34f),
                radius = orbR * 0.36f,
                center = Offset(cx - orbR * 0.28f, cy - orbR * 0.30f),
            )

            // Cute expressive eyes matching current state
            val eyeY = cy - orbR * 0.04f
            val eyeOffsetX = orbR * 0.34f
            val cheekY = cy + orbR * 0.20f
            drawCircle(Color(0x55FFB6C8), orbR * 0.16f, Offset(cx - orbR * 0.48f, cheekY))
            drawCircle(Color(0x55FFB6C8), orbR * 0.16f, Offset(cx + orbR * 0.48f, cheekY))

            when (state) {
                MascotState.SLEEPING -> {
                    // Peaceful closed sleeping crescents
                    val ew = orbR * 0.28f
                    drawArc(
                        color = Color.White,
                        startAngle = 15f,
                        sweepAngle = 150f,
                        useCenter = false,
                        topLeft = Offset(cx - eyeOffsetX - ew / 2f, eyeY - ew / 2f),
                        size = Size(ew, ew),
                        style = strokeThin,
                    )
                    drawArc(
                        color = Color.White,
                        startAngle = 15f,
                        sweepAngle = 150f,
                        useCenter = false,
                        topLeft = Offset(cx + eyeOffsetX - ew / 2f, eyeY - ew / 2f),
                        size = Size(ew, ew),
                        style = strokeThin,
                    )
                    // Floating "Z z z"
                    drawIntoCanvas { canvas ->
                        for (i in 0 until 3) {
                            val zp = (phase + i * 0.32f) % 1f
                            val zx = cx + orbR * (0.65f + zp * 0.55f + i * 0.12f)
                            val zy = cy - orbR * (0.65f + zp * 0.85f)
                            zzzPaint.color = android.graphics.Color.argb(
                                ((1f - zp) * 210f).toInt().coerceIn(0, 255),
                                112, 84, 133,
                            )
                            zzzPaint.textSize = (7.5f + (1f - i * 0.15f) * 3.5f).sp.toPx()
                            canvas.nativeCanvas.drawText(if (i == 0) "Z" else "z", zx, zy, zzzPaint)
                        }
                    }
                }

                MascotState.LISTENING -> {
                    // Attentive bright twinkling eyes
                    val eyeR = orbR * 0.13f
                    drawCircle(Color.White, eyeR, Offset(cx - eyeOffsetX, eyeY))
                    drawCircle(Color.White, eyeR, Offset(cx + eyeOffsetX, eyeY))
                    drawCircle(accent, eyeR * 0.45f, Offset(cx - eyeOffsetX + 1f, eyeY))
                    drawCircle(accent, eyeR * 0.45f, Offset(cx + eyeOffsetX + 1f, eyeY))
                }

                MascotState.THINKING -> {
                    // Pupils softly orbiting as it thinks
                    val lookX = cos(phase * 2f * PI.toFloat()) * orbR * 0.08f
                    val lookY = sin(phase * 2f * PI.toFloat()) * orbR * 0.06f
                    val eyeR = orbR * 0.14f
                    drawCircle(Color.White, eyeR, Offset(cx - eyeOffsetX, eyeY))
                    drawCircle(Color.White, eyeR, Offset(cx + eyeOffsetX, eyeY))
                    drawCircle(Color(0xFF2B1C28), eyeR * 0.5f, Offset(cx - eyeOffsetX + lookX, eyeY + lookY))
                    drawCircle(Color(0xFF2B1C28), eyeR * 0.5f, Offset(cx + eyeOffsetX + lookX, eyeY + lookY))
                }

                MascotState.ALERTING -> {
                    // Alert exclamation beacon in center
                    drawLine(
                        color = Color.White,
                        start = Offset(cx, cy - orbR * 0.34f),
                        end = Offset(cx, cy + orbR * 0.08f),
                        strokeWidth = 2.8.dp.toPx(),
                        cap = StrokeCap.Round,
                    )
                    drawCircle(Color.White, 2.dp.toPx(), Offset(cx, cy + orbR * 0.30f))
                }
            }
        }
    }
}
