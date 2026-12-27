package com.chronocapsule.privacy

import com.chronocapsule.contract.ScreenContract

/**
 * 端侧敏感信息分类及标准脱敏占位符（与云端 Studio 隐私统计协议对齐）。
 */
enum class PiiType(val key: String, val label: String, val placeholder: String) {
    PHONE("phone", "手机号", "[手机号已脱敏]"),
    ID_CARD("id_card", "身份证号", "[身份证已脱敏]"),
    BANK_CARD("bank_card", "银行卡号", "[银行卡已脱敏]"),
    VERIFICATION_CODE("verification_code", "验证码", "[验证码已脱敏]"),
    PASSWORD_PIN("password_pin", "密码/口令", "[密码已脱敏]"),
}

/**
 * 端侧脱敏报告，供 UI 展示「已本地拦截脱敏 X 条敏感信息 · 0 张原图上传」。
 */
data class RedactionReport(
    val redactedText: String,
    val totalMasked: Int,
    val countsByType: Map<PiiType, Int>,
) {
    val hasRedactions: Boolean get() = totalMasked > 0

    fun countOf(type: PiiType): Int = countsByType[type] ?: 0

    fun countsByKey(): Map<String, Int> = countsByType.entries.associate { (type, count) -> type.key to count }

    companion object {
        val EMPTY = RedactionReport(redactedText = "", totalMasked = 0, countsByType = emptyMap())
    }
}

data class PayloadRedactionResult(
    val payload: ScreenContract.Payload,
    val report: RedactionReport,
)

/**
 * 端侧隐私护盾（On-Device PII Redactor）。
 *
 * 所有脱敏规则均在手机本地纯正则/校验和完成，不依赖云端模型、不上传原图：
 * 1. 18 位中国大陆/港澳台居民身份证号 -> [身份证已脱敏]
 * 2. 16–19 位银行卡号（银联/Visa/Mastercard/上下文卡片号） -> [银行卡已脱敏]
 * 3. 11 位中国大陆手机号（含 +86 及空格/短横分隔） -> [手机号已脱敏]
 * 4. 密码 / 支付 PIN / 门禁口令明文 -> [密码已脱敏]
 * 5. 4–6 位短信/登录/安全验证码（严格依赖上下文词，避免误伤车次/航班/价格/年份） -> [验证码已脱敏]
 *
 * 严格保留出行与聚会所需的无害数字：日期、时刻、车次（G7305/D3125）、航班号（MU5116/CA1502）、
 * 价格（¥688/人均80元）、房间号（A302）及人数等。
 */
object PiiRedactor {

    // 1. 18-digit Resident ID card (province 11-65 or 81-83, birth year 19xx/20xx, valid MM/DD, 3 seq + checksum)
    private val ID_CARD_CONTIGUOUS = Regex(
        """(?<![0-9A-Za-z])(?:[1-6]\d|8[1-3])\d{4}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Za-z])"""
    )

    // Contextual spaced ID card such as "身份证号：110101 19900307 123X"
    private val ID_CARD_SPACED_CONTEXT = Regex(
        """((?:身份证号?|证件号|居民身份证)\s*(?:是|为|[:：=])?\s*)(?<![0-9A-Za-z])(?:[1-6]\d|8[1-3])\d{4}[\s-]+(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[\s-]+\d{3}[\dXx](?![0-9A-Za-z])"""
    )

    // 2. Bank card (16-19 digits, contiguous or 4-digit grouped with space/hyphen)
    private val BANK_CARD_CANDIDATE = Regex(
        """(?<![0-9A-Za-z])(?:\d{16,19}|(?:\d{4}[\s-]){3}\d{4,7}|(?:\d{4}[\s-]){4}\d{1,3})(?![0-9A-Za-z])"""
    )
    private val KNOWN_BANK_BIN = Regex("""^(?:62|4|5[1-5]|35|6011|65)\d+$""")
    private val BANK_CONTEXT_BEFORE = Regex(
        """(?:银行卡号?|储蓄卡|信用卡|借记卡|卡号|收款卡|转账到|打款到|工商银行|建设银行|招商银行|农业银行|中国银行|交通银行|邮储银行|民生银行|平安银行|兴业银行|浦发银行)\s*(?:是|为|[:：=])?\s*$"""
    )
    private val NON_BANK_ID_BEFORE = Regex(
        """(?:订单号?|运单号?|快递单号?|快递|流水号?|票号?|单号|参考号|保单号|ETKT|ORDER|TRACKING)\s*(?:[:：=#])?\s*$""",
        RegexOption.IGNORE_CASE,
    )

    // 3. Chinese mobile numbers: 1[3-9]xxxxxxxxx with optional +86 / 86 prefix and space/hyphen grouping
    private val PHONE_NUMBER = Regex(
        """(?<![0-9A-Za-z])(?:\+?86[\s-]?)?1[3-9]\d(?:[\s-]?\d{4}){2}(?![0-9A-Za-z])"""
    )

    // 4. Password / payment PIN hints
    private val PASSWORD_PREFIX = Regex(
        """((?:登录密码|开机密码|锁屏密码|支付密码|取款密码|交易密码|提现密码|银行卡密码|卡密|门禁密码|门锁密码|Wi-?Fi密码|wifi密码|支付\s*PIN|PIN码?|(?<!动态)密码|(?<!动态)口令|(?i:\b(?:password|passwd|pwd|passcode|payment\s*pin|pin\s*code)\b))\s*(?:(?:是|为)\s*|[:：=]\s*|\s+))([A-Za-z0-9!@#$%^&*_+\-.#]{4,32})(?![0-9A-Za-z年元块])"""
    )
    private val PASSWORD_DIRECT_ATTACHED = Regex(
        """((?:登录密码|开机密码|锁屏密码|支付密码|取款密码|交易密码|提现密码|银行卡密码|门禁密码|门锁密码|Wi-?Fi密码|wifi密码|PIN码?))([0-9]{4,12}#?)(?![0-9A-Za-z：:月日年元块¥￥])"""
    )
    private val PASSWORD_REVERSED = Regex(
        """(?<![0-9A-Za-z¥￥])([A-Za-z0-9!@#$%^&*_+\-.#]{4,20})(\s*(?:是|为)\s*(?:我的|你的|咱们的|这个|那个)?(?:登录密码|开机密码|锁屏密码|支付密码|取款密码|交易密码|提现密码|门禁密码|门锁密码|Wi-?Fi密码|wifi密码|密码|支付\s*PIN|PIN码?))"""
    )

    // 5. 4-6 digit SMS / login verification codes (context-gated)
    private val VERIFICATION_CODE_AFTER = Regex(
        """((?:短信验证码|登录验证码|手机验证码|动态验证码|安全验证码|验证码|校验码|动态码|动态口令|动态密码|短信码|安全码|(?i:verification\s*code)|(?i:verify\s*code)|(?i:auth\s*code)|(?i:sms\s*code)|(?i:\bOTP\b))(?:\s*(?:是|为|[:：=]|(?i:is)|(?:发你了|发给你|来了|如下)[，,]?))?\s*)(?<![0-9A-Za-z¥￥])(\d{4,6})(?![0-9A-Za-z：:月日年元块¥￥])"""
    )
    private val VERIFICATION_CODE_BEFORE = Regex(
        """(?<![0-9A-Za-z¥￥])(\d{4,6})(?![0-9A-Za-z：:月日年元块¥￥])(\s*(?:是|为)?\s*(?:(?:您的|你的|我的|本次|登录|短信|手机|动态|安全|的)\s*){0,3}(?:验证码|校验码|动态码|(?i:OTP)))"""
    )

    private val NON_DIGIT = Regex("""\D""")

    /**
     * 对任意文本执行本地敏感信息检测与脱敏。
     */
    fun redact(text: String): RedactionReport {
        if (text.isBlank()) {
            return RedactionReport(text, 0, emptyMap())
        }
        val counts = LinkedHashMap<PiiType, Int>()
        fun record(type: PiiType) {
            counts[type] = (counts[type] ?: 0) + 1
        }

        var current = text

        // Pass 1: 18-digit Resident ID card (contextual spaced first, then contiguous)
        current = ID_CARD_SPACED_CONTEXT.replace(current) { match ->
            record(PiiType.ID_CARD)
            match.groupValues[1] + PiiType.ID_CARD.placeholder
        }
        current = ID_CARD_CONTIGUOUS.replace(current) {
            record(PiiType.ID_CARD)
            PiiType.ID_CARD.placeholder
        }

        // Pass 2: 16-19 digit Bank card numbers
        current = BANK_CARD_CANDIDATE.replace(current) { match ->
            val raw = match.value
            val digits = NON_DIGIT.replace(raw, "")
            if (digits.length !in 16..19) return@replace raw
            val prefixWindow = current.substring((match.range.first - 24).coerceAtLeast(0), match.range.first)
            val hasBankContext = BANK_CONTEXT_BEFORE.containsMatchIn(prefixWindow)
            if (!hasBankContext && NON_BANK_ID_BEFORE.containsMatchIn(prefixWindow)) {
                return@replace raw
            }
            val matchesCard = KNOWN_BANK_BIN.matches(digits) || hasBankContext || passesLuhn(digits)
            if (matchesCard) {
                record(PiiType.BANK_CARD)
                PiiType.BANK_CARD.placeholder
            } else {
                raw
            }
        }

        // Pass 3: Chinese mobile numbers
        current = PHONE_NUMBER.replace(current) {
            record(PiiType.PHONE)
            PiiType.PHONE.placeholder
        }

        // Pass 4: Password / payment PIN hints
        current = PASSWORD_PREFIX.replace(current) { match ->
            val prefix = match.groupValues[1]
            val secret = match.groupValues[2]
            if (secret.startsWith("[") || secret.endsWith("]")) {
                match.value
            } else {
                record(PiiType.PASSWORD_PIN)
                prefix + PiiType.PASSWORD_PIN.placeholder
            }
        }
        current = PASSWORD_DIRECT_ATTACHED.replace(current) { match ->
            record(PiiType.PASSWORD_PIN)
            match.groupValues[1] + PiiType.PASSWORD_PIN.placeholder
        }
        current = PASSWORD_REVERSED.replace(current) { match ->
            val secret = match.groupValues[1]
            if (secret.startsWith("[") || secret.endsWith("]")) {
                match.value
            } else {
                record(PiiType.PASSWORD_PIN)
                PiiType.PASSWORD_PIN.placeholder + match.groupValues[2]
            }
        }

        // Pass 5: 4-6 digit SMS / login verification codes
        current = VERIFICATION_CODE_AFTER.replace(current) { match ->
            record(PiiType.VERIFICATION_CODE)
            match.groupValues[1] + PiiType.VERIFICATION_CODE.placeholder
        }
        current = VERIFICATION_CODE_BEFORE.replace(current) { match ->
            record(PiiType.VERIFICATION_CODE)
            PiiType.VERIFICATION_CODE.placeholder + match.groupValues[2]
        }

        val total = counts.values.sum()
        return RedactionReport(
            redactedText = current,
            totalMasked = total,
            countsByType = counts.toMap(),
        )
    }

    /**
     * 对结构化 OCR 屏幕契约执行整屏本地脱敏，保证 pageTitle / speaker / blocks[*].text 同步脱敏，
     * 满足云端 StrictModel 的 payload.text == blocks.joinToString("\n") 强一致性约束。
     */
    fun redactPayload(payload: ScreenContract.Payload): PayloadRedactionResult {
        val mergedCounts = LinkedHashMap<PiiType, Int>()
        fun absorb(report: RedactionReport) {
            for ((type, count) in report.countsByType) {
                mergedCounts[type] = (mergedCounts[type] ?: 0) + count
            }
        }

        val titleReport = redact(payload.pageTitle)
        absorb(titleReport)

        val redactedBlocks = payload.blocks.map { block ->
            val textReport = redact(block.text)
            absorb(textReport)
            val speakerReport = block.speaker?.let { redact(it) }
            if (speakerReport != null && speakerReport.hasRedactions) {
                // Only count speaker PII when distinct from pageTitle to avoid double-counting single-chat phone headers.
                if (block.speaker != payload.pageTitle) {
                    absorb(speakerReport)
                }
            }
            block.copy(
                speaker = speakerReport?.redactedText ?: block.speaker,
                text = textReport.redactedText,
            )
        }

        val redactedPayload = payload.copy(
            pageTitle = titleReport.redactedText,
            blocks = redactedBlocks,
        )
        val combinedText = redactedBlocks.joinToString("\n") { it.text }
        return PayloadRedactionResult(
            payload = redactedPayload,
            report = RedactionReport(
                redactedText = combinedText,
                totalMasked = mergedCounts.values.sum(),
                countsByType = mergedCounts.toMap(),
            ),
        )
    }

    /**
     * 从已脱敏文本中反推脱敏统计（用于本地历史记录统计兜底）。
     */
    fun countPlaceholders(text: String): Map<PiiType, Int> {
        if (text.isBlank()) return emptyMap()
        val counts = LinkedHashMap<PiiType, Int>()
        for (type in PiiType.values()) {
            var idx = 0
            var found = 0
            while (true) {
                val next = text.indexOf(type.placeholder, idx)
                if (next < 0) break
                found++
                idx = next + type.placeholder.length
            }
            if (found > 0) counts[type] = found
        }
        return counts
    }

    private fun passesLuhn(digits: String): Boolean {
        var sum = 0
        var doubleIt = false
        for (i in digits.length - 1 downTo 0) {
            val d = digits[i] - '0'
            if (d !in 0..9) return false
            val add = if (doubleIt) {
                val doubled = d * 2
                if (doubled > 9) doubled - 9 else doubled
            } else d
            sum += add
            doubleIt = !doubleIt
        }
        return sum % 10 == 0
    }
}
