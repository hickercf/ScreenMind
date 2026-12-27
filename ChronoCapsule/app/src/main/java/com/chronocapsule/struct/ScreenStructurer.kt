package com.chronocapsule.struct

import com.chronocapsule.ocr.OcrLine
import org.json.JSONArray
import org.json.JSONObject

/**
 * 把 OCR 输出的「一堆带坐标的文字」变成「一场对话」。
 *
 * 处理顺序：
 *   L1 状态栏 —— 全部丢弃，但先把时间抠出来
 *   L2 头部   —— 只保留最靠上的一行当 username，下面的在线状态丢弃
 *   L3 正文   —— 只保留头部以下、输入框以上的内容
 *   L4 角色   —— 按 x 坐标判左右：左=peer（对话人），右=self（自己）
 *   L5 群聊   —— 标题带 (人数) 就判为群聊，再给每条消息挂上发言人昵称
 *
 * 群聊和单聊的输出差别：群聊多 chat_type/member_count，且每条消息带 user；
 * 单聊只留一个 username（title），消息里不重复记名字。
 *
 * 所有比例参数都相对屏幕高宽，换设备不用改。
 */
object ScreenStructurer {

    // ---------- 可调参数 ----------

    /** 状态栏占屏幕高度的比例。状态栏文字的中心点低于这个值就判为状态栏 */
    private const val STATUS_BAR_RATIO = 0.075f

    /** 在哪个纵向区间里找标题（避开状态栏，也避开正文） */
    private const val HEADER_SEARCH_TOP = 0.06f
    private const val HEADER_SEARCH_BOTTOM = 0.18f

    /** 标题左侧留出的比例，用来排除返回箭头和头像 */
    private const val HEADER_LEFT_MARGIN = 0.12f

    /** 超过这个比例就是底部输入区（表情、加号、话筒） */
    private const val INPUT_AREA_RATIO = 0.90f

    /** 状态栏溢出带（高屏占比/挖孔屏偶发把运营商/电量挤到 7.5%–11% 区间） */
    private const val STATUS_BAR_BLEED_RATIO = 0.11f

    /** 低于这个置信度的文字不参与结构化 */
    private const val MIN_SCORE = 0.55f

    /** 孤立装饰性单字（如把头像/边框误识为「二」「丨」）的最低置信度门槛 */
    private const val DECORATIVE_GLYPH_MIN_SCORE = 0.72f

    /** 行高小于屏幕高度这个比例的，当作噪声（分隔线、图标碎片） */
    private const val MIN_HEIGHT_RATIO = 0.008f

    /** 群聊标题的长度上限（字符数），超过这个长度的一律不当作昵称 */
    private const val MAX_NAME_CHARS = 16

    /** 常见状态栏运营商、信号、电量、网速残留 */
    private val STATUS_BAR_ARTIFACT = Regex(
        """^(?:5G|4G|3G|2G|HD|VoLTE|Wi-?Fi|WLAN|中国移动|中国联通|中国电信|中国广电|\d{1,3}%|\d+(?:\.\d+)?\s*[KM]B/s|[0-9:.]+\s*[KM]B/s)$""",
        RegexOption.IGNORE_CASE,
    )

    /** 仅由无表意装饰符号/分割线/图标框构成的 OCR 噪声（保留 ？/!/👍 等有语义的简短回复） */
    private val DECORATIVE_SYMBOL_ONLY = Regex(
        """^[\s·•●○□■▪▫△▽◇◆★☆|丨‖/\\_—\-=~…<>«»‹›⋮⋯+×÷°※§@#.,:;'"`^()\[\]{}]+$"""
    )

    /** 容易由聊天头像剪影、语音波纹或分隔线误识出来的孤立低置信度单字 */
    private val ISOLATED_NOISE_GLYPHS = setOf("二", "一", "三", "丨", "口", "人", "入", "八", "十", "丁", "厂")

    /**
     * 群名(人数)：QQ 和微信都用这个格式。
     *   数学建模班(40) ｜ 生权/工作(32) ｜ 考研加油(500)
     * 单人聊天的标题不会带括号人数，所以这个正则就是群聊判据。
     *
     * 不锚定结尾：标题右边常跟着静音铃铛、群公告之类的图标，
     * OCR 会把它们读成零散字符（实测 "生权/工作(32)🔕" → "生权J工作(32)及"）。
     */
    private val GROUP_TITLE = Regex("""^(.+?)\s*[（(]\s*(\d{1,4})\s*[）)]""")

    /** 时间分隔符：20:32 / 10月29日 10:23 / 昨天 20:32 / 上午10:23 之类 */
    private val TIME_LABEL = Regex(
        """^(\d{1,2}:\d{2}(:\d{2})?|昨天\s*\d{1,2}:\d{2}|今天\s*\d{1,2}:\d{2}|前天\s*\d{1,2}:\d{2}|(上午|下午|中午|晚上|凌晨)\s*\d{1,2}:\d{2}|\d{1,2}月\d{1,2}日(\s*\d{1,2}:\d{2})?|\d{4}年\d{1,2}月\d{1,2}日.*)$"""
    )

    /** 从混合文本里抠时间，状态栏那行常被图标污染成 "22:11Ⓢ90A r" 这种 */
    private val TIME_FIND = Regex("""\d{1,2}:\d{2}""")

    /**
     * 系统提示的典型措辞。这类行是居中灰字，不是任何一方说的话，
     * 但按 x 坐标会被判成 self（居中偏右一点点）。要排除掉。
     */
    private val SYSTEM_NOTICE_HINTS = listOf(
        "撤回了一条消息", "加入了群聊", "已加入群聊", "移出群聊", "已退出群聊",
        "领取了", "拆开了", "以上是打招呼的内容", "现在可以开始聊天了",
        "对方开启了朋友验证", "消息已发出，但被对方拒收"
    )

    // ---------- 输出结构 ----------

    data class Message(
        val time: String?,
        val role: String,          // "peer" 或 "self"
        val user: String?,         // 群聊里这条消息的发言人昵称；单聊为 null
        val text: String,
        val left: Int,
        val top: Int,
        val right: Int,
        val bottom: Int
    )

    data class Result(
        val screenTime: String?,
        val title: String?,
        val chatType: String,      // "single" 或 "group"
        val memberCount: Int?,     // 群聊人数
        val messages: List<Message>,
        val json: String,
        val rawLineCount: Int
    ) {
        val isGroup: Boolean get() = chatType == CHAT_GROUP
    }

    // ---------- 主流程 ----------

    fun structure(lines: List<OcrLine>, width: Int, height: Int): Result {
        val h = height.toFloat()
        val w = width.toFloat()

        // ---- L1 状态栏：丢内容，留时间 ----
        val statusBar = lines.filter { it.box.centerY / h < STATUS_BAR_RATIO }
        val screenTime = statusBar
            .mapNotNull { TIME_FIND.find(it.text)?.value }
            .firstOrNull()

        // ---- L2 头部：头部区域里最靠上的一行就是 username ----
        val title = headerLine(lines, width, height)

        // 标题正下方紧贴的那行是"在线 - 4G · 种菜中"这类状态，一并丢掉。
        // 只认"与标题的垂直间距最小且不超过 1.2 倍字高"的那一行，时间分隔符不算。
        val subtitle = title?.let { t ->
            val maxGap = 1.2f * t.box.height
            lines.asSequence()
                .filter {
                    it !== t &&
                        !isTimeLabel(it.text) &&
                        it.box.top >= t.box.centerY &&        // 排除和标题同高的返回键、未读数徽标
                        it.box.top - t.box.bottom <= maxGap
                }
                .minByOrNull { it.box.top - t.box.bottom }
        }

        // 正文的起始线：标题（含状态行）的下沿。没找到标题就退回固定比例。
        val bodyTop: Float = (subtitle ?: title)?.box?.bottom?.toFloat() ?: (HEADER_SEARCH_BOTTOM * h)

        // ---- L3 正文区 ----
        val body = lines.filter {
            val ny = it.box.centerY / h
            it !== title &&
                it !== subtitle &&
                ny >= STATUS_BAR_RATIO &&
                it.box.top > bodyTop &&
                ny < INPUT_AREA_RATIO &&
                it.score >= MIN_SCORE &&
                it.box.height / h >= MIN_HEIGHT_RATIO &&
                it.text.isNotBlank() &&
                !isStatusBarArtifact(it, h) &&
                !isDecorativeNoise(it, w, h) &&
                !isAvatarNoise(it, w)
        }.sortedWith(compareBy({ it.box.top }, { it.box.left }))

        // ---- 群聊判定：标题带 (人数) ----
        val groupMatch = title?.text?.let { GROUP_TITLE.find(it.trim()) }
        val chatType = if (groupMatch != null) CHAT_GROUP else CHAT_SINGLE
        val groupName = groupMatch?.groupValues?.get(1)?.trim() ?: title?.text
        val memberCount = groupMatch?.groupValues?.get(2)?.toIntOrNull()

        // ---- 群聊：把每条气泡上方的发言人昵称找出来 ----
        val nameLines = if (groupMatch != null) detectSpeakerNames(body, w) else emptySet()

        // ---- 统计左右消息列基准线，提升宽气泡与短尾行的左右归属稳健性 ----
        val anchors = estimateColumnAnchors(body, nameLines, w)

        // ---- L4 时间节点 + 左右角色 + 发言人 ----
        val messages = ArrayList<Message>(body.size)
        var currentTime: String? = null
        var currentUser: String? = null
        var previousLine: OcrLine? = null
        var awaitingNamedPeerBubble = false

        for (line in body) {
            if (isTimeLabel(line.text)) {
                currentTime = normalizeTime(line.text)
                previousLine = null
                awaitingNamedPeerBubble = false
                continue
            }
            if (line in nameLines) {
                // 昵称本身不是消息，只改"下一条是谁说的"
                currentUser = line.text.trim()
                previousLine = null
                awaitingNamedPeerBubble = true
                continue
            }
            if (isSystemNotice(line, w)) {
                previousLine = null
                awaitingNamedPeerBubble = false
                continue
            }
            val prior = previousLine
            previousLine = line
            val previousMessage = messages.lastOrNull()
            if (prior != null && previousMessage != null && isWrappedLine(previousMessage, prior, line, w)) {
                val nextText = line.text.trim()
                val separator = if (previousMessage.text.lastOrNull().isAsciiWord() && nextText.firstOrNull().isAsciiWord()) " " else ""
                messages[messages.lastIndex] = previousMessage.copy(
                    text = previousMessage.text.trimEnd() + separator + nextText,
                    left = minOf(previousMessage.left, line.box.left),
                    right = maxOf(previousMessage.right, line.box.right),
                    bottom = maxOf(previousMessage.bottom, line.box.bottom)
                )
                continue
            }
            val role = classifyRole(line, w, anchors, awaitingNamedPeerBubble)
            awaitingNamedPeerBubble = false
            // 自己发言后，下一条别人的消息会重新带昵称；这里先清空避免串台
            if (role == ROLE_SELF) currentUser = ROLE_SELF
            messages.add(
                Message(
                    time = currentTime,
                    role = role,
                    user = if (groupMatch != null) (currentUser ?: role) else null,
                    text = line.text,
                    left = line.box.left,
                    top = line.box.top,
                    right = line.box.right,
                    bottom = line.box.bottom
                )
            )
        }

        return Result(
            screenTime = screenTime,
            title = groupName,
            chatType = chatType,
            memberCount = memberCount,
            messages = messages,
            json = buildJson(screenTime, groupName, chatType, memberCount, messages),
            rawLineCount = lines.size
        )
    }

    // ---------- 工具 ----------

    private data class ColumnAnchors(
        val peerLeftRatio: Float?,
        val selfRightRatio: Float?,
    )

    internal fun headerLine(lines: List<OcrLine>, width: Int, height: Int): OcrLine? =
        lines.asSequence().filter {
            val ny = it.box.centerY / height
            ny >= HEADER_SEARCH_TOP && ny < HEADER_SEARCH_BOTTOM &&
                it.box.left > width * HEADER_LEFT_MARGIN && it.score >= MIN_SCORE &&
                it.box.height.toFloat() / height >= MIN_HEIGHT_RATIO &&
                !isStatusBarArtifact(it, height.toFloat()) &&
                !DECORATIVE_SYMBOL_ONLY.matches(it.text.trim())
        }.minWithOrNull(compareBy({ it.box.top }, { -it.box.height }))

    private fun Char?.isAsciiWord() = this != null && (this in 'a'..'z' || this in 'A'..'Z' || this in '0'..'9')

    private fun isStatusBarArtifact(line: OcrLine, height: Float): Boolean {
        if (line.box.centerY / height >= STATUS_BAR_BLEED_RATIO) return false
        val text = line.text.trim()
        return STATUS_BAR_ARTIFACT.matches(text)
    }

    private fun isDecorativeNoise(line: OcrLine, width: Float, height: Float): Boolean {
        val text = line.text.trim()
        if (text.isEmpty()) return true
        if (DECORATIVE_SYMBOL_ONLY.matches(text)) return true
        // Low-confidence tiny isolated glyphs (e.g. stray "二" / "丨" from UI borders or voice icons)
        if (text.length == 1 && text in ISOLATED_NOISE_GLYPHS && line.score < DECORATIVE_GLYPH_MIN_SCORE) {
            val tiny = line.box.width <= 0.055f * width && line.box.height <= 0.028f * height
            val nearEdge = line.box.left <= 0.115f * width || line.box.right >= 0.885f * width
            if (tiny || nearEdge) return true
        }
        return false
    }

    private fun isAvatarNoise(line: OcrLine, width: Float): Boolean {
        val text = line.text.trim()
        if (text.length > 2) return false
        val margin = .098f * width
        val box = line.box
        val inAvatarLane = box.right <= margin || box.left >= width - margin
        val centerAtEdge = box.centerX < .088f * width || box.centerX > width - .088f * width
        // Small avatar details can decode as CJK glyphs (such as stray "二"). Use the box position
        // so standalone glyphs inside the message column are preserved.
        return (inAvatarLane && box.width <= .072f * width) ||
            (centerAtEdge && text.all { it.code < 128 }) ||
            (centerAtEdge && text.length == 1 && text in ISOLATED_NOISE_GLYPHS && box.width <= .055f * width)
    }

    private fun estimateColumnAnchors(body: List<OcrLine>, nameLines: Set<OcrLine>, width: Float): ColumnAnchors {
        val contentLines = body.filter {
            it !in nameLines && !isTimeLabel(it.text) && !isSystemNotice(it, width)
        }
        val peerLefts = contentLines
            .filter {
                val leftRatio = it.box.left / width
                val rightRatio = it.box.right / width
                leftRatio in 0.08f..0.19f && (width - it.box.right) - it.box.left > 0.05f * width && rightRatio < 0.86f
            }
            .map { it.box.left / width }
            .sorted()
        val selfRights = contentLines
            .filter {
                val leftRatio = it.box.left / width
                val rightRatio = it.box.right / width
                rightRatio in 0.81f..0.92f && it.box.left - (width - it.box.right) > 0.05f * width && leftRatio > 0.14f
            }
            .map { it.box.right / width }
            .sorted()
        return ColumnAnchors(
            peerLeftRatio = peerLefts.getOrNull(peerLefts.size / 2),
            selfRightRatio = selfRights.getOrNull(selfRights.size / 2),
        )
    }

    private fun classifyRole(
        line: OcrLine,
        width: Float,
        anchors: ColumnAnchors,
        awaitingNamedPeerBubble: Boolean,
    ): String {
        if (awaitingNamedPeerBubble) return ROLE_PEER
        val leftRatio = line.box.left / width
        val rightRatio = line.box.right / width
        val leftGap = leftRatio
        val rightGap = 1f - rightRatio
        val widthRatio = line.box.width / width

        // For wide bubbles close to the screen center, snap to the established peer-left / self-right
        // gutter anchor rather than relying solely on midpoint crossing.
        if (widthRatio >= 0.55f && kotlin.math.abs(leftGap - rightGap) <= 0.045f) {
            val peerDist = anchors.peerLeftRatio?.let { kotlin.math.abs(leftRatio - it) }
            val selfDist = anchors.selfRightRatio?.let { kotlin.math.abs(rightRatio - it) }
            if (peerDist != null && selfDist != null && kotlin.math.abs(peerDist - selfDist) >= 0.012f) {
                return if (peerDist < selfDist) ROLE_PEER else ROLE_SELF
            }
            if (peerDist != null && peerDist <= 0.025f && leftRatio <= 0.14f) return ROLE_PEER
            if (selfDist != null && selfDist <= 0.025f && rightRatio >= 0.86f) return ROLE_SELF
        }
        return if (line.box.centerX < width * 0.5f) ROLE_PEER else ROLE_SELF
    }

    private fun isWrappedLine(message: Message, previous: OcrLine, next: OcrLine, width: Float): Boolean {
        val height = maxOf(previous.box.height, next.box.height)
        val gap = next.box.top - previous.box.bottom
        val leftOffset = next.box.left - message.left
        val leftTolerance = maxOf(.018f * width, .5f * height)
        if (gap < -.12f * height || gap > .9f * height || leftOffset < -leftTolerance) return false

        // A wrapped right-aligned (self) bubble can break earlier than 39% width (e.g. before a long
        // token) and leave a short tail like "行。" aligned to the same indented left margin.
        val selfAlignedTail = message.role == ROLE_SELF &&
            message.left >= width * .18f &&
            message.right - message.left >= width * .26f &&
            leftOffset <= leftTolerance &&
            next.box.right <= message.right + .65f * height
        if (selfAlignedTail) return true

        // A wrapped bubble uses one text margin even if its short last line crosses the screen midpoint.
        if (message.right - message.left < width * .39f) return false
        if (leftOffset <= leftTolerance && next.box.right <= message.right + .65f * height) return true

        // Tightly stacked lines can have an inset when OCR skips line-leading punctuation.
        // A word or time wrapped to the next line can also make that line wider.
        return gap <= .36f * height && leftOffset <= 1.65f * height &&
            next.box.right <= message.right + 1.8f * height
    }

    private fun isTimeLabel(text: String): Boolean {
        val t = text.trim().replace(" ", "")
        if (t.isEmpty()) return false
        // 只有时间、很短，才可能是分隔符；避免把"我十点钟"这种正文误判
        if (t.length > 16) return false
        return TIME_LABEL.matches(t)
    }

    private fun normalizeTime(text: String): String = text.trim()

    /**
     * 系统提示：措辞命中 + 位置居中。
     *
     * 只看措辞会误伤正文（"我领取了快递"），只看居中会误伤很宽的气泡，
     * 两条一起用才稳。
     */
    private fun isSystemNotice(line: OcrLine, w: Float): Boolean {
        if (SYSTEM_NOTICE_HINTS.none { line.text.contains(it) }) return false
        return kotlin.math.abs(line.box.centerX - w * 0.5f) <= 0.12f * w
    }

    /**
     * 群聊里每条左侧气泡上方都有一行小小的发言人昵称（QQ 和微信排版一致）。
     *
     * 判据（必须同时满足）：
     *   1. 在左半边，且不是时间分隔符
     *   2. 下一行是一条左侧气泡
     *   3. 和气泡之间的空隙是"半个字高左右"——同一个气泡内部的行距只有 0.2 个字高，
     *      昵称和气泡之间是 0.7 左右，这是区分"昵称"和"气泡换行"最可靠的信号
     *   4. 昵称的左边比气泡正文更靠左：昵称贴着气泡外沿起排，正文有内边距
     *      （刷卡片的"学习通签到"就是靠这条排除的，它在正文右边）
     */
    private fun detectSpeakerNames(body: List<OcrLine>, w: Float): Set<OcrLine> {
        val names = HashSet<OcrLine>()
        for (i in 0 until body.size - 1) {
            val name = body[i]
            val bubble = body[i + 1]

            if (name.box.centerX >= w * 0.5f) continue            // 右侧是自己的气泡，没有昵称
            if (bubble.box.centerX >= w * 0.56f) continue         // 允许较宽的左侧气泡略微越过中线，但排除右侧气泡
            if (bubble.box.left >= w * 0.25f) continue            // 左侧气泡起点应落在左列区
            if (isTimeLabel(name.text)) continue
            if (name.text.trim().length > MAX_NAME_CHARS) continue
            if (name.box.height > bubble.box.height) continue     // 昵称不会比正文还高

            // 昵称从气泡外沿起排，正文左右有内边距，所以昵称更靠左，但不能相距过远（避免误把短气泡当成右侧宽气泡的昵称）
            val inset = (bubble.box.left - name.box.left).toFloat()
            if (inset <= 0f || inset > 0.06f * w) continue

            // 间距：气泡内换行只有 0.2 个字高，昵称到气泡有 0.6~0.8 个
            // 下界用昵称自己字高算（气泡框里带表情时会被撑高，拿它算比值会漏判）
            val gap = (bubble.box.top - name.box.bottom).toFloat()
            if (gap < 0.5f * name.box.height || gap > 1.2f * bubble.box.height) continue

            names.add(name)
        }
        return names
    }

    private fun buildJson(
        screenTime: String?,
        title: String?,
        chatType: String,
        memberCount: Int?,
        messages: List<Message>
    ): String {
        val root = JSONObject()
        root.put("app", "unknown")
        root.put("chat_type", chatType)
        root.put("screen_time", screenTime ?: JSONObject.NULL)
        root.put("title", title ?: JSONObject.NULL)
        if (chatType == CHAT_GROUP) {
            root.put("member_count", memberCount ?: JSONObject.NULL)
        }

        val arr = JSONArray()
        for (m in messages) {
            val o = JSONObject()
            o.put("time", m.time ?: JSONObject.NULL)
            o.put("role", m.role)
            if (chatType == CHAT_GROUP) o.put("user", m.user ?: m.role)
            o.put("text", m.text)
            o.put("bbox", JSONArray(listOf(m.left, m.top, m.right, m.bottom)))
            arr.put(o)
        }
        root.put("messages", arr)
        return root.toString(2)
    }

    const val ROLE_PEER = "peer"
    const val ROLE_SELF = "self"
    const val CHAT_SINGLE = "single"
    const val CHAT_GROUP = "group"
}
