package cn.weiguang.app.data

import android.content.Context
import com.chronocapsule.privacy.PiiType
import com.chronocapsule.privacy.RedactionReport
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.time.Instant

/**
 * 端侧隐私护盾实时统计快照（原图永不上传，rawImagesUploaded 恒为 0）。
 */
data class LocalPrivacyStats(
    val totalMasked: Int = 0,
    val screensProcessed: Int = 0,
    val rawImagesUploaded: Int = 0,
    val countsByType: Map<PiiType, Int> = emptyMap(),
    val lastMaskedAt: String? = null,
    val lastMaskedCount: Int = 0,
) {
    fun countOf(type: PiiType): Int = countsByType[type] ?: 0
}

/**
 * 进程级持久化端侧隐私护盾统计存储。
 * 在任何 OCR 文本写入本机线索或离开设备之前更新计数，供首页徽标与隐私护盾卡片实时订阅。
 */
object PrivacyShieldRuntime {
    private const val PREFS_NAME = "privacy_shield_stats"
    private const val KEY_TOTAL = "total_masked"
    private const val KEY_SCREENS = "screens_processed"
    private const val KEY_LAST_AT = "last_masked_at"
    private const val KEY_LAST_COUNT = "last_masked_count"
    private const val KEY_TYPE_PREFIX = "type_"

    private val lock = Any()
    private var loaded = false
    private val mutable = MutableStateFlow(LocalPrivacyStats())

    fun observe(context: Context): StateFlow<LocalPrivacyStats> {
        ensureLoaded(context.applicationContext)
        return mutable.asStateFlow()
    }

    fun current(context: Context): LocalPrivacyStats {
        ensureLoaded(context.applicationContext)
        return mutable.value
    }

    fun record(context: Context, report: RedactionReport, isScreen: Boolean = true): LocalPrivacyStats {
        val appContext = context.applicationContext
        synchronized(lock) {
            ensureLoadedLocked(appContext)
            val prev = mutable.value
            val merged = LinkedHashMap<PiiType, Int>(prev.countsByType)
            for ((type, count) in report.countsByType) {
                if (count > 0) merged[type] = (merged[type] ?: 0) + count
            }
            val next = LocalPrivacyStats(
                totalMasked = prev.totalMasked + report.totalMasked,
                screensProcessed = prev.screensProcessed + if (isScreen) 1 else 0,
                rawImagesUploaded = 0,
                countsByType = merged.toMap(),
                lastMaskedAt = if (report.hasRedactions) Instant.now().toString() else prev.lastMaskedAt,
                lastMaskedCount = if (report.hasRedactions) report.totalMasked else prev.lastMaskedCount,
            )
            persistLocked(appContext, next)
            mutable.value = next
            return next
        }
    }

    fun reset(context: Context) {
        val appContext = context.applicationContext
        synchronized(lock) {
            val fresh = LocalPrivacyStats()
            appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).edit().clear().apply()
            loaded = true
            mutable.value = fresh
        }
    }

    private fun ensureLoaded(appContext: Context) {
        if (loaded) return
        synchronized(lock) { ensureLoadedLocked(appContext) }
    }

    private fun ensureLoadedLocked(appContext: Context) {
        if (loaded) return
        val prefs = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val counts = LinkedHashMap<PiiType, Int>()
        for (type in PiiType.values()) {
            val count = prefs.getInt(KEY_TYPE_PREFIX + type.key, 0)
            if (count > 0) counts[type] = count
        }
        mutable.value = LocalPrivacyStats(
            totalMasked = prefs.getInt(KEY_TOTAL, counts.values.sum()),
            screensProcessed = prefs.getInt(KEY_SCREENS, 0),
            rawImagesUploaded = 0,
            countsByType = counts.toMap(),
            lastMaskedAt = prefs.getString(KEY_LAST_AT, null),
            lastMaskedCount = prefs.getInt(KEY_LAST_COUNT, 0),
        )
        loaded = true
    }

    private fun persistLocked(appContext: Context, value: LocalPrivacyStats) {
        val editor = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).edit()
            .putInt(KEY_TOTAL, value.totalMasked)
            .putInt(KEY_SCREENS, value.screensProcessed)
            .putInt(KEY_LAST_COUNT, value.lastMaskedCount)
        if (value.lastMaskedAt != null) editor.putString(KEY_LAST_AT, value.lastMaskedAt)
        else editor.remove(KEY_LAST_AT)
        for (type in PiiType.values()) {
            editor.putInt(KEY_TYPE_PREFIX + type.key, value.countOf(type))
        }
        editor.apply()
    }
}
