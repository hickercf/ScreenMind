package cn.weiguang.app.ui.home

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.CalendarContract
import cn.weiguang.app.home.AuraCard
import cn.weiguang.app.home.AuraDeepLink
import java.time.Instant
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId

/**
 * 真实 Android 系统意图跳转：高德导航（androidamap:// -> geo: -> Web 降级）与系统日历一键写入。
 */
object AuraDeepLinks {

    fun openAmapNavigation(
        context: Context,
        name: String,
        address: String = "",
        customUri: String? = null,
        fallbackUrl: String? = null,
    ): String {
        val keyword = listOf(name.trim(), address.trim()).filter { it.isNotEmpty() }.joinToString(" ").ifBlank { "附近目的地" }
        val encodedName = Uri.encode(name.trim().ifBlank { keyword })
        val encodedQuery = Uri.encode(keyword)
        val candidates = buildList {
            if (!customUri.isNullOrBlank()) add(customUri)
            add("androidamap://poi?sourceApplication=ScreenMind&keywords=$encodedName&dev=0")
            add("geo:0,0?q=$encodedQuery")
            if (!fallbackUrl.isNullOrBlank()) add(fallbackUrl)
            add("https://uri.amap.com/search?keyword=$encodedQuery")
        }.distinct()

        for (uriText in candidates) {
            if (tryStartView(context, uriText)) {
                return when {
                    uriText.startsWith("androidamap://") || uriText.startsWith("amapuri://") -> "已唤起高德地图导航：$name"
                    uriText.startsWith("geo:") -> "已唤起地图应用：$name"
                    else -> "已在浏览器打开地图：$name"
                }
            }
        }
        return "当前设备未找到可用的地图或浏览器应用"
    }

    fun openNativeCalendarInsert(
        context: Context,
        title: String,
        startIso: String? = null,
        endIso: String? = null,
        location: String = "",
        description: String = "",
        allDay: Boolean = false,
    ): String {
        val startMillis = parseEpochMillis(startIso) ?: (System.currentTimeMillis() + 3600_000L)
        val endMillis = parseEpochMillis(endIso)?.takeIf { it > startMillis } ?: (startMillis + 3600_000L)
        val intent = Intent(Intent.ACTION_INSERT).apply {
            data = CalendarContract.Events.CONTENT_URI
            putExtra(CalendarContract.Events.TITLE, title.ifBlank { "ScreenMind 日程" })
            putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, startMillis)
            putExtra(CalendarContract.EXTRA_EVENT_END_TIME, endMillis)
            if (allDay) putExtra(CalendarContract.EXTRA_EVENT_ALL_DAY, true)
            if (location.isNotBlank()) putExtra(CalendarContract.Events.EVENT_LOCATION, location)
            if (description.isNotBlank()) putExtra(CalendarContract.Events.DESCRIPTION, description)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return try {
            context.startActivity(intent)
            "已打开系统日历添加「${title.ifBlank { "日程" }}」"
        } catch (_: ActivityNotFoundException) {
            "当前设备未找到系统日历应用"
        } catch (_: SecurityException) {
            "无法打开系统日历，请检查系统权限"
        }
    }

    fun openDeepLink(
        context: Context,
        link: AuraDeepLink,
        card: AuraCard,
        fallbackLocation: String = "",
    ): String {
        return when (link.type.uppercase()) {
            "AMAP_NAV" -> openAmapNavigation(
                context = context,
                name = fallbackLocation.ifBlank { card.scheduleDetails?.place ?: card.title },
                address = "",
                customUri = link.uri.takeIf { it.isNotBlank() },
                fallbackUrl = link.fallbackUrl,
            )
            "CALENDAR_INSERT" -> openNativeCalendarInsert(
                context = context,
                title = card.title,
                startIso = card.scheduledAt,
                endIso = card.endsAt,
                location = fallbackLocation.ifBlank { card.scheduleDetails?.place ?: card.subtitle },
                description = card.originalText.ifBlank { card.subtitle },
                allDay = card.allDay,
            )
            else -> {
                val uris = listOfNotNull(
                    link.uri.takeIf { it.isNotBlank() },
                    link.fallbackUrl?.takeIf { it.isNotBlank() },
                )
                for (uri in uris) {
                    if (tryStartView(context, uri)) return "已打开：${link.label.ifBlank { "外部链接" }}"
                }
                "当前设备暂无法打开「${link.label.ifBlank { link.type }}」"
            }
        }
    }

    private fun tryStartView(context: Context, uriString: String): Boolean {
        return try {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(uriString)).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true
        } catch (_: ActivityNotFoundException) {
            false
        } catch (_: SecurityException) {
            false
        } catch (_: IllegalArgumentException) {
            false
        }
    }

    private fun parseEpochMillis(iso: String?): Long? {
        if (iso.isNullOrBlank()) return null
        return runCatching { Instant.parse(iso).toEpochMilli() }.getOrNull()
            ?: runCatching { OffsetDateTime.parse(iso).toInstant().toEpochMilli() }.getOrNull()
            ?: runCatching { LocalDateTime.parse(iso).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli() }.getOrNull()
    }
}
