package cn.weiguang.app.ui.home

import androidx.compose.ui.graphics.Color
import cn.weiguang.app.ui.SakuraLight
import java.util.Locale

/** Unified Sakura Pink Cute Cartoon palette for AuraFlow Home & detail sheets (WCAG AA+). */
object AuraColors {
    val ScreenBg = Color(0xFFFFF7FA)
    val ScreenBgBottom = Color(0xFFFFEAF2)
    val CardSolidTop = Color(0xFFFFFFFF)
    val CardSolidBottom = Color(0xFFFFFBFD)
    val CardNowTop = Color(0xFFFFEFF5)
    val CardNowBottom = Color(0xFFFFDCE9)
    val GlassPanel = Color(0xFFFFFFFF)
    val SheetBg = Color(0xFFFFF7FA)
    val MiniSheetTop = Color(0xFFFFFFFF)
    val MiniSheetBottom = Color(0xFFFFE4EE)

    val TextPrimary = SakuraLight.onSurface          // Berry Ink #3D1D2C (~13:1)
    val TextSecondary = SakuraLight.onSurfaceVariant // Rose-Plum #7D4D63 (~6.5:1)
    val TextMuted = Color(0xFF9B6980)
    val Hairline = Color(0xFFF9C6D9)                 // Soft sakura cartoon border
    val HairlineStrong = Color(0xFFF4AAC5)
    val Rose = Color(0xFFD12F6E)                     // Primary vivid sakura (WCAG AA+ on white & blush)
    val SakuraBright = Color(0xFFFF6B9D)             // Playful sakura pink accent
    val SakuraPetal = Color(0xFFFFB7D1)              // Pastel petal fill
    val SakuraShadow = Color(0x36EC6698)             // Rosy pillow shadow
    val Tint = Color(0xFFFFE4EE)                     // Soft pill fill

    // Pastel Cartoon Category Accents (WCAG AA+ ink + bright pastel alt)
    val Travel = Color(0xFF1C72B8)
    val TravelAlt = Color(0xFF4DB8FF)
    val Dining = Color(0xFFC24D22)
    val DiningAlt = Color(0xFFFF8A5B)
    val Shopping = Color(0xFF127A54)
    val ShoppingAlt = Color(0xFF2EC98A)
    val Explore = Color(0xFF7340C8)
    val ExploreGold = Color(0xFFB8541C)
    val Office = Color(0xFF7A48C4)
    val OfficeAlt = Color(0xFFB37CFF)
    val Rest = Color(0xFF8C4E70)
    val Alert = Color(0xFFD22653)
}

data class AuraPalette(
    val accent: Color,
    val alt: Color,
    val label: String
)

fun auraPalette(themeKey: String): AuraPalette = when (themeKey) {
    "travel" -> AuraPalette(AuraColors.Travel, AuraColors.TravelAlt, "出行订票")
    "dining" -> AuraPalette(AuraColors.Dining, AuraColors.DiningAlt, "聚餐社交")
    "shopping" -> AuraPalette(AuraColors.Shopping, AuraColors.ShoppingAlt, "线下购物")
    "explore" -> AuraPalette(AuraColors.Explore, AuraColors.ExploreGold, "城市漫游")
    "office" -> AuraPalette(AuraColors.Office, AuraColors.OfficeAlt, "事务日程")
    "alert" -> AuraPalette(AuraColors.Alert, AuraColors.Dining, "异常预警")
    else -> AuraPalette(AuraColors.SakuraBright, AuraColors.OfficeAlt, "静默放空")
}

fun formatCountdownHms(totalSeconds: Int): String {
    val safe = totalSeconds.coerceAtLeast(0)
    val h = safe / 3600
    val m = (safe % 3600) / 60
    val s = safe % 60
    return String.format(Locale.US, "%02d:%02d:%02d", h, m, s)
}
