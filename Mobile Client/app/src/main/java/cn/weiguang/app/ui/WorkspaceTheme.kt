package cn.weiguang.app.ui

import android.graphics.drawable.ColorDrawable
import android.view.Window
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.window.DialogWindowProvider
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import cn.weiguang.app.R

internal val SakuraLight = lightColorScheme(
    primary = Color(0xFFD12F6E), onPrimary = Color.White,
    primaryContainer = Color(0xFFFFE4EE), onPrimaryContainer = Color(0xFF6D2345),
    secondary = Color(0xFF9C5473), onSecondary = Color.White,
    secondaryContainer = Color(0xFFFFEDF4), onSecondaryContainer = Color(0xFF5D2740),
    tertiary = Color(0xFFC24D22), tertiaryContainer = Color(0xFFFFECE5),
    outline = Color(0xFFE99BB8), background = Color(0xFFFFF7FA),
    surface = Color(0xFFFFFFFF), onSurface = Color(0xFF3D1D2C),
    onBackground = Color(0xFF3D1D2C), onSurfaceVariant = Color(0xFF7D4D63),
    surfaceVariant = Color(0xFFFFEEF4), outlineVariant = Color(0xFFF9C6D9),
    surfaceContainerLow = Color(0xFFFFFBFD), surfaceContainer = Color(0xFFFFF0F6),
    surfaceContainerHigh = Color(0xFFFFE4EE), surfaceContainerHighest = Color(0xFFFED7E6),
    inverseSurface = Color(0xFF472235), inverseOnSurface = Color(0xFFFFF1F6), inversePrimary = Color(0xFFFF9CC0),
    surfaceTint = Color.Transparent
)
private val WorkspaceDark = darkColorScheme(
    primary = Color(0xFFFF85B3), onPrimary = Color(0xFF4B142C),
    primaryContainer = Color(0xFF5A233D), onPrimaryContainer = Color(0xFFFFE4EE),
    secondary = Color(0xFFE9B2C9), onSecondary = Color(0xFF431A2D),
    secondaryContainer = Color(0xFF412338), onSecondaryContainer = Color(0xFFFFE8F1),
    tertiary = Color(0xFFFFAA88), tertiaryContainer = Color(0xFF4D2922),
    outline = Color(0xFFB57B96), background = Color(0xFF1A101B),
    surface = Color(0xFF241626), onSurface = Color(0xFFFFF1F6),
    onBackground = Color(0xFFFFF1F6), onSurfaceVariant = Color(0xFFE0BACB),
    surfaceVariant = Color(0xFF362138), outlineVariant = Color(0xFF5A3450),
    surfaceContainerLow = Color(0xFF211423), surfaceContainer = Color(0xFF2D1B30),
    surfaceContainerHigh = Color(0xFF3A233D), surfaceContainerHighest = Color(0xFF482C4B),
    inverseSurface = Color(0xFFFFE8F1), inverseOnSurface = Color(0xFF3D1D2C), inversePrimary = Color(0xFFEC4E89),
    surfaceTint = Color.Transparent
)

private val RoundedFont = FontFamily(
    Font(R.font.screenmind_rounded_regular, FontWeight.Normal),
    Font(R.font.screenmind_rounded_bold, FontWeight.Bold),
)

private val CleanSansFont = FontFamily.SansSerif

private fun TextStyle.displayRounded(weight: FontWeight = FontWeight.Bold) =
    copy(fontFamily = RoundedFont, fontWeight = weight)

private fun TextStyle.cleanBody(weight: FontWeight = FontWeight.Normal) =
    copy(fontFamily = CleanSansFont, fontWeight = weight)

private val WorkspaceTypography = Typography().let {
    it.copy(
        displaySmall = it.displaySmall.displayRounded(FontWeight.Bold).copy(fontSize = 32.sp, lineHeight = 40.sp, letterSpacing = (-0.5).sp),
        headlineLarge = it.headlineLarge.displayRounded(FontWeight.Bold).copy(fontSize = 27.sp, lineHeight = 35.sp, letterSpacing = (-0.3).sp),
        headlineMedium = it.headlineMedium.displayRounded(FontWeight.Bold).copy(fontSize = 22.sp, lineHeight = 30.sp),
        headlineSmall = it.headlineSmall.displayRounded(FontWeight.Bold).copy(fontSize = 19.sp, lineHeight = 26.sp),
        titleLarge = it.titleLarge.displayRounded(FontWeight.Bold).copy(fontSize = 18.sp, lineHeight = 25.sp),
        titleMedium = it.titleMedium.cleanBody(FontWeight.SemiBold).copy(fontSize = 16.sp, lineHeight = 23.sp, letterSpacing = 0.1.sp),
        titleSmall = it.titleSmall.cleanBody(FontWeight.SemiBold).copy(fontSize = 14.sp, lineHeight = 20.sp),
        bodyLarge = it.bodyLarge.cleanBody(FontWeight.Normal).copy(fontSize = 15.5.sp, lineHeight = 24.sp, letterSpacing = 0.15.sp),
        bodyMedium = it.bodyMedium.cleanBody(FontWeight.Normal).copy(fontSize = 14.sp, lineHeight = 21.sp, letterSpacing = 0.15.sp),
        bodySmall = it.bodySmall.cleanBody(FontWeight.Normal).copy(fontSize = 12.5.sp, lineHeight = 18.sp, letterSpacing = 0.2.sp),
        labelLarge = it.labelLarge.cleanBody(FontWeight.SemiBold).copy(fontSize = 13.sp, lineHeight = 18.sp, letterSpacing = 0.3.sp),
        labelMedium = it.labelMedium.cleanBody(FontWeight.Medium).copy(fontSize = 12.sp, lineHeight = 16.sp, letterSpacing = 0.3.sp),
        labelSmall = it.labelSmall.cleanBody(FontWeight.Medium).copy(fontSize = 11.sp, lineHeight = 15.sp, letterSpacing = 0.3.sp),
    )
}

private val WorkspaceShapes = Shapes(
    extraSmall = RoundedCornerShape(12.dp),
    small = RoundedCornerShape(16.dp),
    medium = RoundedCornerShape(20.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(28.dp),
)

@Composable
internal fun WorkspaceTheme(mode: String, window: Window, content: @Composable () -> Unit) {
    val dark = when (mode) {
        "dark" -> true
        "light" -> false
        else -> isSystemInDarkTheme()
    }
    val colors = if (dark) WorkspaceDark else SakuraLight
    LaunchedEffect(window, dark) {
        window.setBackgroundDrawable(ColorDrawable(colors.background.toArgb()))
        window.updateBarIcons(lightBackground = !dark)
    }
    MaterialTheme(
        colorScheme = colors,
        typography = WorkspaceTypography,
        shapes = WorkspaceShapes,
        content = content,
    )
}

private fun Window.updateBarIcons(lightBackground: Boolean) {
    WindowCompat.getInsetsController(this, decorView).apply {
        isAppearanceLightStatusBars = lightBackground
        isAppearanceLightNavigationBars = lightBackground
    }
}

@Composable
internal fun WorkspaceSheetBars() {
    val window = (LocalView.current.parent as? DialogWindowProvider)?.window ?: return
    val lightBackground = MaterialTheme.colorScheme.surface.luminance() > 0.5f
    LaunchedEffect(window, lightBackground) { window.updateBarIcons(lightBackground) }
}

@Composable
internal fun WorkspaceCard(
    accent: Boolean = false,
    modifier: Modifier = Modifier,
    contentPadding: PaddingValues = PaddingValues(horizontal = 18.dp, vertical = 16.dp),
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val isLight = colors.background.luminance() > 0.5f
    val containerColor by animateColorAsState(
        targetValue = if (accent) colors.surfaceContainerLow else colors.surface,
        animationSpec = tween(220),
        label = "card container",
    )
    val rosyShadow = if (isLight) Color(0x38EC6698) else Color(0x40000000)
    Surface(
        modifier = modifier
            .fillMaxWidth()
            .shadow(
                elevation = if (accent) 7.dp else 4.dp,
                shape = MaterialTheme.shapes.large,
                clip = false,
                ambientColor = rosyShadow,
                spotColor = rosyShadow,
            ),
        shape = MaterialTheme.shapes.large,
        color = containerColor,
        contentColor = colors.onSurface,
        tonalElevation = 0.dp,
        shadowElevation = 0.dp,
        border = BorderStroke(
            width = if (accent) 1.6.dp else 1.4.dp,
            color = if (accent) colors.primary.copy(alpha = if (isLight) 0.34f else 0.40f) else colors.outlineVariant,
        ),
    ) {
        Column(
            modifier = Modifier.padding(contentPadding),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            content = content,
        )
    }
}

@Composable
internal fun WorkspaceHeader(
    title: String,
    description: String? = null,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier.fillMaxWidth().padding(top = 6.dp, bottom = 2.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text(
            text = title,
            modifier = Modifier.semantics { heading() },
            style = MaterialTheme.typography.headlineLarge,
            color = MaterialTheme.colorScheme.onBackground,
        )
        description?.let {
            Text(
                text = it,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
internal fun WorkspaceGlyph(
    icon: ImageVector,
    accent: Boolean = false,
) {
    val colors = MaterialTheme.colorScheme
    Surface(
        shape = RoundedCornerShape(15.dp),
        color = if (accent) colors.primaryContainer else colors.secondaryContainer,
        contentColor = if (accent) colors.primary else colors.onSecondaryContainer,
        border = BorderStroke(1.dp, if (accent) colors.primary.copy(alpha = 0.28f) else colors.outlineVariant.copy(alpha = 0.85f)),
    ) {
        Box(Modifier.size(42.dp), contentAlignment = Alignment.Center) {
            Icon(icon, null, Modifier.size(20.dp))
        }
    }
}

@Composable
internal fun WorkspaceActionRow(
    icon: ImageVector,
    title: String,
    onClick: () -> Unit,
    description: String? = null,
    enabled: Boolean = true,
    modifier: Modifier = Modifier,
    titleMaxLines: Int = Int.MAX_VALUE,
    onClickLabel: String? = null,
) {
    val colors = MaterialTheme.colorScheme
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (isPressed) 0.985f else 1f,
        animationSpec = spring(stiffness = Spring.StiffnessMediumLow),
        label = "row press scale",
    )
    Row(
        modifier = modifier
            .fillMaxWidth()
            .graphicsLayer { scaleX = scale; scaleY = scale }
            .clip(MaterialTheme.shapes.medium)
            .clickable(
                interactionSource = interactionSource,
                indication = ripple(),
                enabled = enabled,
                role = Role.Button,
                onClickLabel = onClickLabel,
                onClick = onClick,
            )
            .heightIn(min = 56.dp)
            .padding(vertical = 6.dp, horizontal = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        WorkspaceGlyph(icon)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleMedium,
                color = if (enabled) colors.onSurface else colors.onSurfaceVariant,
                maxLines = titleMaxLines,
                overflow = TextOverflow.Ellipsis,
            )
            description?.let {
                Text(
                    text = it,
                    style = MaterialTheme.typography.bodySmall,
                    color = colors.onSurfaceVariant,
                )
            }
        }
        Surface(
            shape = CircleShape,
            color = colors.surfaceContainer,
            contentColor = colors.onSurfaceVariant,
        ) {
            Box(Modifier.size(28.dp), contentAlignment = Alignment.Center) {
                Icon(
                    Icons.AutoMirrored.Outlined.ArrowForward,
                    null,
                    modifier = Modifier.size(15.dp),
                )
            }
        }
    }
}

@Composable
internal fun WorkspaceBadge(
    text: String,
    modifier: Modifier = Modifier,
    accent: Boolean = false,
) {
    val colors = MaterialTheme.colorScheme
    Surface(
        shape = CircleShape,
        color = if (accent) colors.primaryContainer else colors.secondaryContainer,
        contentColor = if (accent) colors.onPrimaryContainer else colors.onSecondaryContainer,
        border = BorderStroke(1.dp, if (accent) colors.primary.copy(alpha = 0.34f) else colors.outlineVariant),
    ) {
        Text(
            text = text,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp).then(modifier),
            style = MaterialTheme.typography.labelLarge,
        )
    }
}

@Composable
internal fun WorkspaceButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    secondary: Boolean = false,
    content: @Composable RowScope.() -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val isLight = colors.background.luminance() > 0.5f
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (isPressed) 0.965f else 1f,
        animationSpec = spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessMedium),
        label = "button scale",
    )
    val buttonShape = CircleShape
    Button(
        onClick = onClick,
        modifier = modifier
            .heightIn(min = 48.dp)
            .graphicsLayer { scaleX = scale; scaleY = scale }
            .then(
                if (!secondary && enabled && isLight) {
                    Modifier.shadow(
                        elevation = 6.dp,
                        shape = buttonShape,
                        clip = false,
                        ambientColor = Color(0x45EC4E89),
                        spotColor = Color(0x45EC4E89),
                    )
                } else Modifier
            ),
        enabled = enabled,
        interactionSource = interactionSource,
        shape = buttonShape,
        elevation = ButtonDefaults.buttonElevation(
            defaultElevation = 0.dp,
            pressedElevation = 0.dp,
            disabledElevation = 0.dp,
        ),
        border = if (secondary) BorderStroke(1.25.dp, colors.outlineVariant) else null,
        colors = if (secondary) {
            ButtonDefaults.filledTonalButtonColors(
                containerColor = colors.secondaryContainer,
                contentColor = colors.onSecondaryContainer,
            )
        } else {
            ButtonDefaults.buttonColors(
                containerColor = colors.primary,
                contentColor = colors.onPrimary,
            )
        },
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 11.dp),
        content = content,
    )
}
