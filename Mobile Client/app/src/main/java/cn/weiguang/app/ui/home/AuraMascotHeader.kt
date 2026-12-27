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
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.rotate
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

private val MascotCardPetals = listOf(
    Triple(0.14f, 0.18f, -24f),
    Triple(0.84f, 0.16f, 28f),
    Triple(0.93f, 0.56f, -18f),
    Triple(0.46f, 0.11f, 34f),
)

/**
 * 樱花粉卡通萌宠 Aura 小助手头部（支持 4 种实时感知状态：SLEEPING / LISTENING / THINKING / ALERTING）。
 * 全部画笔、描边与渐变均通过 remember 缓存，动画位移与弹性缩放严格在 graphicsLayer GPU 层执行。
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
        MascotState.SLEEPING -> AuraColors.SakuraBright
        MascotState.LISTENING -> AuraColors.Travel
        MascotState.THINKING -> AuraColors.Explore
        MascotState.ALERTING -> AuraColors.Alert
    }
    val targetAlt = when (state) {
        MascotState.SLEEPING -> Color(0xFFFFB5D0)
        MascotState.LISTENING -> AuraColors.ShoppingAlt
        MascotState.THINKING -> AuraColors.SakuraBright
        MascotState.ALERTING -> AuraColors.DiningAlt
    }
    val accent by animateColorAsState(targetAccent, tween(420), label = "mascotAccent")
    val alt by animateColorAsState(targetAlt, tween(420), label = "mascotAlt")

    val statusBadge = when (state) {
        MascotState.SLEEPING -> "🌸 静默守候"
        MascotState.LISTENING -> "✨ 端侧感知"
        MascotState.THINKING -> "🌸 推理中"
        MascotState.ALERTING -> "🎀 行程预警"
    }

    val shape = remember { RoundedCornerShape(28.dp) }
    val cardGradient = remember(accent) {
        Brush.linearGradient(
            listOf(
                Color(0xFFFFF0F6),
                Color(0xFFFFFFFF),
                accent.copy(alpha = 0.08f),
            )
        )
    }

    Box(
        modifier = modifier
            .fillMaxWidth()
            .testTag("aura-mascot-header")
            .shadow(
                elevation = 8.dp,
                shape = shape,
                clip = false,
                ambientColor = AuraColors.SakuraShadow,
                spotColor = AuraColors.SakuraShadow,
            )
            .clip(shape)
            .background(cardGradient)
            .border(
                width = if (state == MascotState.ALERTING) 1.8.dp else 1.5.dp,
                color = if (state == MascotState.ALERTING) AuraColors.Alert.copy(alpha = 0.58f) else AuraColors.Hairline,
                shape = shape,
            )
            .then(if (state == MascotState.ALERTING && onAlertClick != null) Modifier.clickable(onClick = onAlertClick) else Modifier),
    ) {
        // Subtle drifting pastel sakura petals on card backdrop
        Canvas(modifier = Modifier.matchParentSize()) {
            val petalSize = Size(9.dp.toPx(), 4.8.dp.toPx())
            val half = Offset(4.5.dp.toPx(), 2.4.dp.toPx())
            MascotCardPetals.forEach { (rx, ry, deg) ->
                val c = Offset(size.width * rx, size.height * ry)
                rotate(deg, c) {
                    drawOval(AuraColors.SakuraPetal.copy(alpha = 0.42f), c - half, petalSize)
                }
            }
        }

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 13.dp),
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
                    modifier = Modifier.size(72.dp),
                )

                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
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
                                .border(1.dp, accent.copy(alpha = 0.36f), CircleShape)
                                .padding(horizontal = 8.dp, vertical = 2.5.dp),
                        ) {
                            Text(
                                text = statusBadge,
                                color = if (state == MascotState.SLEEPING) AuraColors.Rose else accent,
                                fontSize = 10.sp,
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
                        lineHeight = 17.5.sp,
                    )
                }
            }

            // Cute pastel mint-sakura On-Device Privacy Shield strip
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(CircleShape)
                    .background(Color(0xFFEEFAF4))
                    .border(1.dp, AuraColors.ShoppingAlt.copy(alpha = 0.38f), CircleShape)
                    .then(if (onPrivacyClick != null) Modifier.clickable(onClick = onPrivacyClick) else Modifier)
                    .padding(horizontal = 11.dp, vertical = 6.5.dp),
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
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }
}

/**
 * 可爱卡通樱花团子（Chibi Sakura Mochi Spirit）自定义 Canvas 动画组件：
 * - 圆润软萌的樱花粉麻薯轮廓 + 卡通描边 + 垂耳小耳朵 + 头顶 5 瓣小樱花（配嫩黄花蕊）+ 腮红
 * - 4 种动态表情与氛围特效：SLEEPING 呼吸打盹+漂浮 Zzz / LISTENING 粉青涟漪+星星眼 / THINKING 环绕小花瓣 / ALERTING 惊喜小感叹号+警戒光环
 */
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
                    MascotState.SLEEPING -> 3200
                    MascotState.LISTENING -> 2100
                    MascotState.THINKING -> 2000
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
                durationMillis = if (state == MascotState.ALERTING) 580 else 1850,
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
    val strokeFeature = remember(density) { Stroke(width = with(density) { 1.9.dp.toPx() }, cap = StrokeCap.Round) }
    val strokeOutline = remember(density) { Stroke(width = with(density) { 1.7.dp.toPx() }, cap = StrokeCap.Round) }
    val strokeOrbit = remember(density) { Stroke(width = with(density) { 2.2.dp.toPx() }, cap = StrokeCap.Round) }
    val strokeRipple = remember(density) { Stroke(width = with(density) { 1.4.dp.toPx() }) }

    val bobPx = with(density) {
        when (state) {
            MascotState.SLEEPING -> (breathe - 0.5f) * 2.dp.toPx()
            MascotState.LISTENING -> -breathe * 3.5.dp.toPx()
            MascotState.THINKING -> (breathe - 0.5f) * 4.dp.toPx()
            MascotState.ALERTING -> -breathe * 3.dp.toPx()
        }
    }
    // Squishy mochi squash-and-stretch on GPU graphicsLayer
    val mochiScaleX = when (state) {
        MascotState.SLEEPING -> 0.98f + breathe * 0.05f
        MascotState.ALERTING -> 0.96f + breathe * 0.07f
        else -> 1f
    }
    val mochiScaleY = when (state) {
        MascotState.SLEEPING -> 1.02f - breathe * 0.04f
        MascotState.ALERTING -> 1.03f - breathe * 0.05f
        else -> 1f
    }

    val outlineColor = remember { Color(0xFFD65685) }
    val faceInk = remember { Color(0xFF4A2034) }
    val blushColor = remember { Color(0x99FF79A8) }
    val bodyFill = when (state) {
        MascotState.SLEEPING -> Color(0xFFFFDCEB)
        MascotState.LISTENING -> Color(0xFFFFE5F1)
        MascotState.THINKING -> Color(0xFFFCE2F6)
        MascotState.ALERTING -> Color(0xFFFFDCE5)
    }

    Box(modifier = modifier, contentAlignment = Alignment.Center) {
        Canvas(
            modifier = Modifier
                .fillMaxSize()
                .graphicsLayer {
                    translationY = bobPx
                    scaleX = mochiScaleX
                    scaleY = mochiScaleY
                },
        ) {
            val w = size.width
            val h = size.height
            val cx = w * 0.5f
            val cy = h * 0.56f
            val orbR = size.minDimension * 0.30f

            // Soft pastel aura pillow behind mochi spirit
            drawCircle(
                color = accent.copy(alpha = 0.14f + 0.08f * breathe),
                radius = orbR * (1.42f + 0.10f * breathe),
                center = Offset(cx, cy),
            )

            // State-specific ambient rings / orbiting petals
            when (state) {
                MascotState.LISTENING -> {
                    for (i in 0 until 3) {
                        val p = (phase + i * 0.33f) % 1f
                        val r = orbR * (1.06f + p * 0.64f)
                        drawCircle(
                            color = (if (i % 2 == 0) AuraColors.SakuraBright else alt).copy(alpha = (1f - p) * 0.62f),
                            radius = r,
                            center = Offset(cx, cy),
                            style = strokeRipple,
                        )
                    }
                }

                MascotState.THINKING -> {
                    val orbitR = orbR * 1.40f
                    val arcTopLeft = Offset(cx - orbitR, cy - orbitR)
                    val arcSize = Size(orbitR * 2f, orbitR * 2f)
                    val angle1 = phase * 360f
                    drawArc(
                        color = AuraColors.SakuraBright.copy(alpha = 0.72f),
                        startAngle = angle1,
                        sweepAngle = 92f,
                        useCenter = false,
                        topLeft = arcTopLeft,
                        size = arcSize,
                        style = strokeOrbit,
                    )
                    drawArc(
                        color = AuraColors.Explore.copy(alpha = 0.55f),
                        startAngle = -angle1 + 140f,
                        sweepAngle = 72f,
                        useCenter = false,
                        topLeft = arcTopLeft,
                        size = arcSize,
                        style = strokeRipple,
                    )
                    // 3 orbiting mini pastel sakura petals
                    for (k in 0 until 3) {
                        val rad = (angle1 + k * 120f) * PI.toFloat() / 180f
                        val pt = Offset(cx + cos(rad) * orbitR, cy + sin(rad) * orbitR)
                        rotate(angle1 + k * 60f, pt) {
                            drawOval(
                                color = if (k == 0) AuraColors.SakuraBright else AuraColors.SakuraPetal,
                                topLeft = pt - Offset(3.5.dp.toPx(), 2.dp.toPx()),
                                size = Size(7.dp.toPx(), 4.dp.toPx()),
                            )
                        }
                    }
                }

                MascotState.ALERTING -> {
                    val r1 = orbR * (1.14f + phase * 0.52f)
                    drawCircle(
                        color = AuraColors.Alert.copy(alpha = (1f - phase) * 0.78f),
                        radius = r1,
                        center = Offset(cx, cy),
                        style = strokeOrbit,
                    )
                    val p2 = (phase + 0.5f) % 1f
                    drawCircle(
                        color = AuraColors.DiningAlt.copy(alpha = (1f - p2) * 0.58f),
                        radius = orbR * (1.14f + p2 * 0.52f),
                        center = Offset(cx, cy),
                        style = strokeRipple,
                    )
                }

                MascotState.SLEEPING -> {
                    drawCircle(
                        color = AuraColors.Hairline,
                        radius = orbR * 1.24f,
                        center = Offset(cx, cy),
                        style = strokeRipple,
                    )
                }
            }

            // Cute floppy mochi ears (left & right)
            val earW = orbR * 0.44f
            val earH = orbR * 0.72f
            val leftEar = Offset(cx - orbR * 0.92f, cy - orbR * 0.04f)
            val rightEar = Offset(cx + orbR * 0.92f, cy - orbR * 0.04f)
            val earTilt = if (state == MascotState.LISTENING) 14f + breathe * 6f else 22f
            rotate(-earTilt, leftEar) {
                drawOval(Color(0xFFFFB8D3), leftEar - Offset(earW / 2f, earH / 2f), Size(earW, earH))
                drawOval(outlineColor, leftEar - Offset(earW / 2f, earH / 2f), Size(earW, earH), style = strokeOutline)
            }
            rotate(earTilt, rightEar) {
                drawOval(Color(0xFFFFB8D3), rightEar - Offset(earW / 2f, earH / 2f), Size(earW, earH))
                drawOval(outlineColor, rightEar - Offset(earW / 2f, earH / 2f), Size(earW, earH), style = strokeOutline)
            }

            // Squishy round chibi mochi body (slightly wider than tall for cute cartoon proportions)
            val bodyW = orbR * 2.12f
            val bodyH = orbR * 1.92f
            val bodyTopLeft = Offset(cx - bodyW / 2f, cy - bodyH / 2f)
            drawOval(bodyFill, bodyTopLeft, Size(bodyW, bodyH))
            // Soft rosy bottom shade & top milk highlight
            drawOval(
                color = Color(0x36FF6B9D),
                topLeft = Offset(cx - bodyW * 0.42f, cy + bodyH * 0.08f),
                size = Size(bodyW * 0.84f, bodyH * 0.36f),
            )
            drawOval(
                color = Color.White.copy(alpha = 0.70f),
                topLeft = Offset(cx - bodyW * 0.32f, cy - bodyH * 0.38f),
                size = Size(bodyW * 0.36f, bodyH * 0.22f),
            )
            drawOval(outlineColor, bodyTopLeft, Size(bodyW, bodyH), style = strokeOutline)

            // 5-petal mini cherry blossom on top-left of head
            drawMiniSakuraBlossom(
                center = Offset(cx - orbR * 0.56f, cy - orbR * 0.72f),
                petalRadius = orbR * 0.24f,
                rotationDeg = phase * if (state == MascotState.THINKING) 360f else 0f,
            )

            // Rosy kawaii oval blush cheeks
            val cheekY = cy + orbR * 0.16f
            val cheekSize = Size(orbR * 0.36f, orbR * 0.20f)
            drawOval(blushColor, Offset(cx - orbR * 0.64f - cheekSize.width / 2f, cheekY - cheekSize.height / 2f), cheekSize)
            drawOval(blushColor, Offset(cx + orbR * 0.64f - cheekSize.width / 2f, cheekY - cheekSize.height / 2f), cheekSize)

            // Expressive kawaii eyes & cute mouth per state
            val eyeY = cy - orbR * 0.04f
            val eyeOffsetX = orbR * 0.36f
            when (state) {
                MascotState.SLEEPING -> {
                    val ew = orbR * 0.30f
                    drawArc(
                        color = faceInk,
                        startAngle = 20f,
                        sweepAngle = 140f,
                        useCenter = false,
                        topLeft = Offset(cx - eyeOffsetX - ew / 2f, eyeY - ew / 2f),
                        size = Size(ew, ew),
                        style = strokeFeature,
                    )
                    drawArc(
                        color = faceInk,
                        startAngle = 20f,
                        sweepAngle = 140f,
                        useCenter = false,
                        topLeft = Offset(cx + eyeOffsetX - ew / 2f, eyeY - ew / 2f),
                        size = Size(ew, ew),
                        style = strokeFeature,
                    )
                    // Cute tiny peaceful "u" mouth
                    drawArc(
                        color = outlineColor,
                        startAngle = 15f,
                        sweepAngle = 150f,
                        useCenter = false,
                        topLeft = Offset(cx - orbR * 0.11f, cy + orbR * 0.10f),
                        size = Size(orbR * 0.22f, orbR * 0.18f),
                        style = strokeFeature,
                    )
                    // Floating pastel pink "Z z z"
                    drawIntoCanvas { canvas ->
                        for (i in 0 until 3) {
                            val zp = (phase + i * 0.32f) % 1f
                            val zx = cx + orbR * (0.68f + zp * 0.50f + i * 0.10f)
                            val zy = cy - orbR * (0.68f + zp * 0.78f)
                            zzzPaint.color = android.graphics.Color.argb(
                                ((1f - zp) * 230f).toInt().coerceIn(0, 255),
                                236, 78, 137,
                            )
                            zzzPaint.textSize = (7.5f + (1f - i * 0.15f) * 3.5f).sp.toPx()
                            canvas.nativeCanvas.drawText(if (i == 0) "Z" else "z", zx, zy, zzzPaint)
                        }
                    }
                }

                MascotState.LISTENING -> {
                    val eyeR = orbR * 0.16f
                    drawCircle(faceInk, eyeR, Offset(cx - eyeOffsetX, eyeY))
                    drawCircle(faceInk, eyeR, Offset(cx + eyeOffsetX, eyeY))
                    // Big anime catchlight + tiny lower sparkle
                    drawCircle(Color.White, eyeR * 0.42f, Offset(cx - eyeOffsetX - eyeR * 0.26f, eyeY - eyeR * 0.28f))
                    drawCircle(Color.White, eyeR * 0.42f, Offset(cx + eyeOffsetX - eyeR * 0.26f, eyeY - eyeR * 0.28f))
                    drawCircle(Color.White, eyeR * 0.20f, Offset(cx - eyeOffsetX + eyeR * 0.28f, eyeY + eyeR * 0.26f))
                    drawCircle(Color.White, eyeR * 0.20f, Offset(cx + eyeOffsetX + eyeR * 0.28f, eyeY + eyeR * 0.26f))
                    // Happy cute smile
                    drawArc(
                        color = faceInk,
                        startAngle = 10f,
                        sweepAngle = 160f,
                        useCenter = false,
                        topLeft = Offset(cx - orbR * 0.14f, cy + orbR * 0.08f),
                        size = Size(orbR * 0.28f, orbR * 0.20f),
                        style = strokeFeature,
                    )
                }

                MascotState.THINKING -> {
                    val lookX = cos(phase * 2f * PI.toFloat()) * orbR * 0.06f
                    val lookY = -orbR * 0.05f + sin(phase * 2f * PI.toFloat()) * orbR * 0.04f
                    val eyeR = orbR * 0.15f
                    drawCircle(faceInk, eyeR, Offset(cx - eyeOffsetX + lookX, eyeY + lookY))
                    drawCircle(faceInk, eyeR, Offset(cx + eyeOffsetX + lookX, eyeY + lookY))
                    drawCircle(Color.White, eyeR * 0.38f, Offset(cx - eyeOffsetX + lookX - eyeR * 0.22f, eyeY + lookY - eyeR * 0.24f))
                    drawCircle(Color.White, eyeR * 0.38f, Offset(cx + eyeOffsetX + lookX - eyeR * 0.22f, eyeY + lookY - eyeR * 0.24f))
                    // Tiny curious "o" mouth
                    drawCircle(outlineColor, orbR * 0.08f, Offset(cx, cy + orbR * 0.20f))
                }

                MascotState.ALERTING -> {
                    // Wide surprised eyes + cute "O" mouth + floating pink alert sticker badge
                    val eyeR = orbR * 0.16f
                    drawCircle(faceInk, eyeR, Offset(cx - eyeOffsetX, eyeY))
                    drawCircle(faceInk, eyeR, Offset(cx + eyeOffsetX, eyeY))
                    drawCircle(Color.White, eyeR * 0.40f, Offset(cx - eyeOffsetX - eyeR * 0.24f, eyeY - eyeR * 0.24f))
                    drawCircle(Color.White, eyeR * 0.40f, Offset(cx + eyeOffsetX - eyeR * 0.24f, eyeY - eyeR * 0.24f))
                    drawOval(
                        color = AuraColors.Alert,
                        topLeft = Offset(cx - orbR * 0.11f, cy + orbR * 0.12f),
                        size = Size(orbR * 0.22f, orbR * 0.24f),
                    )
                    // Floating mini exclamation sticker on top-right
                    val badgeCenter = Offset(cx + orbR * 0.84f, cy - orbR * 0.88f)
                    drawCircle(AuraColors.Alert, orbR * 0.34f, badgeCenter)
                    drawCircle(Color.White, orbR * 0.34f, badgeCenter, style = strokeRipple)
                    drawLine(
                        color = Color.White,
                        start = Offset(badgeCenter.x, badgeCenter.y - orbR * 0.16f),
                        end = Offset(badgeCenter.x, badgeCenter.y + orbR * 0.03f),
                        strokeWidth = 2.dp.toPx(),
                        cap = StrokeCap.Round,
                    )
                    drawCircle(Color.White, 1.3.dp.toPx(), Offset(badgeCenter.x, badgeCenter.y + orbR * 0.14f))
                }
            }
        }
    }
}

private fun DrawScope.drawMiniSakuraBlossom(center: Offset, petalRadius: Float, rotationDeg: Float = 0f) {
    val petalSize = Size(petalRadius * 1.15f, petalRadius * 1.65f)
    for (i in 0 until 5) {
        val angle = rotationDeg + i * 72f
        val rad = (angle - 90f) * PI.toFloat() / 180f
        val pc = Offset(center.x + cos(rad) * petalRadius * 0.72f, center.y + sin(rad) * petalRadius * 0.72f)
        rotate(angle, pc) {
            drawOval(
                color = Color(0xFFFF86B4),
                topLeft = pc - Offset(petalSize.width / 2f, petalSize.height / 2f),
                size = petalSize,
            )
            drawOval(
                color = Color(0xFFFFC5DC),
                topLeft = pc - Offset(petalSize.width * 0.30f, petalSize.height * 0.32f),
                size = Size(petalSize.width * 0.60f, petalSize.height * 0.56f),
            )
        }
    }
    drawCircle(Color(0xFFFFD86B), petalRadius * 0.42f, center)
}
