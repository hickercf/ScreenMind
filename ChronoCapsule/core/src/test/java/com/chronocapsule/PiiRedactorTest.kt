package com.chronocapsule

import com.chronocapsule.contract.ScreenContract
import com.chronocapsule.privacy.PiiRedactor
import com.chronocapsule.privacy.PiiType
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PiiRedactorTest {

    @Test
    fun masksChineseMobileNumbersInMultipleFormats() {
        val input = "到了打我 13812345678，备用 +86 159-8888-7777 或 186 0011 2233。"
        val report = PiiRedactor.redact(input)
        assertEquals("到了打我 [手机号已脱敏]，备用 [手机号已脱敏] 或 [手机号已脱敏]。", report.redactedText)
        assertEquals(3, report.totalMasked)
        assertEquals(3, report.countOf(PiiType.PHONE))
    }

    @Test
    fun masksEighteenDigitIdCardsWithoutFalsePhoneMatch() {
        val input = "帮我订高铁票，身份证号：11010119900307123X，同行人 310101 19920815 4567。"
        val report = PiiRedactor.redact(input)
        assertEquals("帮我订高铁票，身份证号：[身份证已脱敏]，同行人 310101 19920815 4567。", report.redactedText)
        assertEquals(1, report.countOf(PiiType.ID_CARD))
        assertEquals(0, report.countOf(PiiType.PHONE))

        val contextualSpaced = PiiRedactor.redact("身份证 310101 19920815 456X 确认无误")
        assertEquals("身份证 [身份证已脱敏] 确认无误", contextualSpaced.redactedText)
        assertEquals(1, contextualSpaced.countOf(PiiType.ID_CARD))
    }

    @Test
    fun masksBankCardsAndIgnoresOrderTrackingNumbers() {
        val input = "AA转我 6222021234567890123，或者招商卡 6214 8301 2345 6789，快递单号 998877665544332211"
        val report = PiiRedactor.redact(input)
        assertEquals("AA转我 [银行卡已脱敏]，或者招商卡 [银行卡已脱敏]，快递单号 998877665544332211", report.redactedText)
        assertEquals(2, report.countOf(PiiType.BANK_CARD))
        assertEquals(0, report.countOf(PiiType.PHONE))
    }

    @Test
    fun masksVerificationCodesAndPasswordPins() {
        val sms = "【航旅平台】您的登录验证码是 482910，5分钟内有效。7391 为本次校验码。123456 是本次短信验证码，482910 是您的登录验证码。支付密码：889900，WiFi密码 Screen2026!"
        val report = PiiRedactor.redact(sms)
        assertEquals(
            "【航旅平台】您的登录验证码是 [验证码已脱敏]，5分钟内有效。[验证码已脱敏] 为本次校验码。[验证码已脱敏] 是本次短信验证码，[验证码已脱敏] 是您的登录验证码。支付密码：[密码已脱敏]，WiFi密码 [密码已脱敏]",
            report.redactedText
        )
        assertEquals(4, report.countOf(PiiType.VERIFICATION_CODE))
        assertEquals(2, report.countOf(PiiType.PASSWORD_PIN))
        assertEquals(6, report.totalMasked)
    }

    @Test
    fun preservesHarmlessTripPartyPricesDatesTimesAndTrainFlightNumbers() {
        val harmless = "12月1日 19:40 乘 G7305（备选 MU5116 / CA1502 / D3125）从上海虹桥到杭州东站，" +
            "票价 ¥688，4人聚餐人均80元，酒店每晚450元，2026-12-03 09:30 去苏州博物馆，" +
            "A302 会议室讨论，步行10分钟，预算1200元，共12人参加。密码忘了，回头重置。"
        val report = PiiRedactor.redact(harmless)
        assertEquals(harmless, report.redactedText)
        assertEquals(0, report.totalMasked)
        assertFalse(report.hasRedactions)
        assertTrue(report.countsByType.isEmpty())
    }

    @Test
    fun redactionIsIdempotentAndLockstepsStructuredScreenPayload() {
        val payload = ScreenContract.Payload(
            eventId = "evt-privacy-1",
            sessionId = "sess-privacy-1",
            appPackage = "com.tencent.mm",
            appName = "微信",
            pageTitle = "13800138000",
            capturedAt = "2026-12-01T10:00:00+08:00",
            blocks = listOf(
                ScreenContract.Block("bubble-1", "chat", "13800138000", "G7305 票价¥688，手机号13911112222", "2026-12-01T09:58:00+08:00", null),
                ScreenContract.Block("bubble-2", "chat", "我", "收到，验证码：592014，已发你", "2026-12-01T09:59:00+08:00", null),
            )
        )
        val first = PiiRedactor.redactPayload(payload)
        assertEquals("[手机号已脱敏]", first.payload.pageTitle)
        assertEquals("[手机号已脱敏]", first.payload.blocks[0].speaker)
        assertEquals("G7305 票价¥688，手机号[手机号已脱敏]", first.payload.blocks[0].text)
        assertEquals("收到，验证码：[验证码已脱敏]，已发你", first.payload.blocks[1].text)
        assertEquals(3, first.report.totalMasked)
        assertEquals(2, first.report.countOf(PiiType.PHONE))
        assertEquals(1, first.report.countOf(PiiType.VERIFICATION_CODE))
        assertEquals(first.payload.blocks.joinToString("\n") { it.text }, first.report.redactedText)

        // Second pass must not double-count or mutate placeholders.
        val second = PiiRedactor.redactPayload(first.payload)
        assertEquals(first.payload, second.payload)
        assertEquals(0, second.report.totalMasked)

        val counted = PiiRedactor.countPlaceholders(first.report.redactedText)
        assertEquals(1, counted[PiiType.PHONE])
        assertEquals(1, counted[PiiType.VERIFICATION_CODE])
    }
}
