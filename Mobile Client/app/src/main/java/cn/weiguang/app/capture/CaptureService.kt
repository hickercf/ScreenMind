package cn.weiguang.app.capture

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.CancellationSignal
import android.os.SystemClock
import android.provider.CalendarContract
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import cn.weiguang.app.R
import cn.weiguang.app.data.PrivacyShieldRuntime
import com.chronocapsule.privacy.PiiRedactor
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.coroutines.resume

data class CalendarEntry(val title: String, val text: String, val startsAt: String)

private const val LOCATION_TIMEOUT_MS = 12_000L
private const val MAX_LOCATION_AGE_NS = 60_000_000_000L
private const val LOCATION_OFF = "请在系统设置中开启定位，或手动记录地点。"

class CaptureService(private val context: Context) {
    suspend fun structuredWithReport(uri: Uri): RecognizedCapture = withContext(Dispatchers.IO) {
        val bitmap = decodeScreenshot(context, uri)
        try { ChronoCapture.recognizeDetailed(context, bitmap) } finally { bitmap.recycle() }
    }
    suspend fun structured(uri: Uri): com.chronocapsule.contract.ScreenContract.Payload =
        structuredWithReport(uri).payload
    suspend fun recognize(uri: Uri): String = withContext(Dispatchers.IO) {
        val recognizer = TextRecognition.getClient(ChineseTextRecognizerOptions.Builder().build())
        try {
            val image = InputImage.fromFilePath(context, uri)
            val text = recognizer.process(image).await().text
            check(text.isNotBlank()) { "没有识别到文字，请选择清晰的截图" }
            check(text.length <= 10000) { "截图文字过多，请裁剪后分次导入" }
            val report = PiiRedactor.redact(text)
            PrivacyShieldRuntime.record(context, report, isScreen = true)
            report.redactedText
        } finally { recognizer.close() }
    }

    suspend fun calendar(): List<CalendarEntry> = withContext(Dispatchers.IO) {
        check(ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALENDAR) == PackageManager.PERMISSION_GRANTED) { "需要日历读取权限" }
        val start = System.currentTimeMillis()
        val builder = CalendarContract.Instances.CONTENT_URI.buildUpon()
        ContentUris.appendId(builder, start)
        ContentUris.appendId(builder, start + 7L * 86400000)
        val columns = arrayOf(CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN, CalendarContract.Instances.END, CalendarContract.Instances.EVENT_LOCATION)
        val result = mutableListOf<CalendarEntry>()
        val formatter = DateTimeFormatter.ofPattern("MM-dd HH:mm").withZone(ZoneId.systemDefault())
        context.contentResolver.query(builder.build(), columns, null, null, "begin ASC")?.use { cursor ->
            while (cursor.moveToNext() && result.size < 30) {
                val title = cursor.getString(0) ?: "未命名日程"
                val from = Instant.ofEpochMilli(cursor.getLong(1))
                val to = Instant.ofEpochMilli(cursor.getLong(2))
                val location = cursor.getString(3).orEmpty()
                result += CalendarEntry(title, "$title\n${formatter.format(from)} — ${formatter.format(to)}\n$location".trim(), from.toString())
            }
        }
        result
    }

    @SuppressLint("MissingPermission")
    suspend fun location(): Location {
        check(hasLocationPermission()) { "请先允许 ScreenMind 获取大致位置。" }
        val manager = checkNotNull(context.getSystemService(LocationManager::class.java)) { "这台设备暂时无法定位。" }
        check(LocationManagerCompat.isLocationEnabled(manager)) { LOCATION_OFF }
        val enabled = manager.getProviders(true)
        val providers = listOf(LocationManager.FUSED_PROVIDER, LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER)
            .filter(enabled::contains)
        check(providers.isNotEmpty()) { "这台设备暂时没有可用的定位方式，可以手动记录地点。" }

        // The network and satellite fixes may arrive at different times. Cancel the others after the first usable result.
        val point = withTimeoutOrNull(LOCATION_TIMEOUT_MS) {
            channelFlow {
                for (provider in providers) launch {
                    val location = currentLocation(manager, provider)
                    if (location != null && isRecentFix(location)) send(location)
                }
            }.firstOrNull()
        }
        check(hasLocationPermission()) { "定位权限已关闭，可以在系统设置中重新授权。" }
        check(LocationManagerCompat.isLocationEnabled(manager)) { LOCATION_OFF }
        return checkNotNull(point) { "暂时没能取得当前位置。请到信号较好的地方重试，或手动记录地点。" }
    }

    private fun hasLocationPermission() =
        ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    private fun isRecentFix(point: Location): Boolean =
        point.elapsedRealtimeNanos > 0 && SystemClock.elapsedRealtimeNanos() - point.elapsedRealtimeNanos in 0..MAX_LOCATION_AGE_NS

    @SuppressLint("MissingPermission")
    private suspend fun currentLocation(manager: LocationManager, provider: String): Location? =
        suspendCancellableCoroutine { continuation ->
            val signal = CancellationSignal()
            continuation.invokeOnCancellation { signal.cancel() }
            try {
                LocationManagerCompat.getCurrentLocation(manager, provider, signal, context.mainExecutor) { location ->
                    if (continuation.isActive) continuation.resume(location)
                }
            } catch (_: SecurityException) {
                // Some devices require a different permission for a particular provider.
                if (continuation.isActive) continuation.resume(null)
            } catch (_: IllegalArgumentException) {
                // A provider can disappear while changing system settings.
                if (continuation.isActive) continuation.resume(null)
            }
        }

    fun notifyTest() {
        if (Build.VERSION.SDK_INT >= 33) check(ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) { "请先允许通知" }
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("weiguang-test", "设备联调提醒", NotificationManager.IMPORTANCE_DEFAULT))
        check(manager.areNotificationsEnabled()) { "系统通知已关闭，请在系统设置中开启" }
        manager.notify(41, NotificationCompat.Builder(context, "weiguang-test")
            .setSmallIcon(R.drawable.ic_launcher).setContentTitle("ScreenMind · 通知测试")
            .setContentText("如已开启穿戴应用的通知转发，请检查腕上是否收到这条提醒。")
            .setStyle(NotificationCompat.BigTextStyle().bigText("如已开启穿戴应用的通知转发，请检查腕上是否收到这条提醒。此测试不表示已接入健康数据。"))
            .setAutoCancel(true).build())
    }
}
