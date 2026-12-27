package cn.weiguang.app.data

import com.chronocapsule.privacy.PiiType
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

private val clueDate = DateTimeFormatter.ofPattern("uuuu年M月d日 HH:mm", Locale.CHINA)

internal fun friendlyPrivacyTokens(text: String): String {
    var result = text
    for (type in PiiType.values()) {
        if (result.contains(type.placeholder)) {
            val friendly = when (type) {
                PiiType.PHONE -> "🔒 手机号已隐藏"
                PiiType.ID_CARD -> "🔒 身份证已隐藏"
                PiiType.BANK_CARD -> "🔒 银行卡已隐藏"
                PiiType.VERIFICATION_CODE -> "🔒 验证码已隐藏"
                PiiType.PASSWORD_PIN -> "🔒 密码已隐藏"
            }
            result = result.replace(type.placeholder, friendly)
        }
    }
    return result
}

internal fun clueDisplayText(raw: String): String {
    val text = raw.trim()
    if (!text.startsWith('{') && !text.startsWith('[')) return friendlyPrivacyTokens(raw)
    val structured = runCatching {
        val reader = JSONTokener(text)
        reader.nextValue().takeIf { reader.nextClean() == '\u0000' }
    }.getOrNull()
    if (structured is JSONArray && !text.drop(1).trimStart().startsWith('{')) return friendlyPrivacyTokens(raw)
    if (structured !is JSONObject && structured !is JSONArray) return friendlyPrivacyTokens(raw)
    val changes = (structured as? JSONObject)?.optJSONArray("schedule_changes")
    val descriptions = (0 until (changes?.length() ?: 0)).mapNotNull { index ->
        val change = changes?.optJSONObject(index) ?: return@mapNotNull null
        val title = (change.opt("title") as? String)?.trim()?.takeIf { it.isNotEmpty() }
            ?: return@mapNotNull null
        val at = runCatching { OffsetDateTime.parse(change.optString("at")).format(clueDate) }.getOrNull()
        if (at == null) title else "$title 安排在 $at"
    }
    return friendlyPrivacyTokens(descriptions.joinToString("\n").ifEmpty { "这条线索暂无可显示的摘要。" })
}
