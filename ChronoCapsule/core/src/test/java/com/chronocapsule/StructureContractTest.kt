package com.chronocapsule

import com.chronocapsule.contract.ScreenContract
import com.chronocapsule.dedup.CrossScreenDeduper
import com.chronocapsule.ocr.OcrBox
import com.chronocapsule.ocr.OcrLine
import com.chronocapsule.struct.ScreenStructurer
import org.junit.Assert.*
import org.junit.Test
import java.time.OffsetDateTime
import java.time.ZoneId

class StructureContractTest {
    @Test fun structuredChatPreservesSpeakerTimeAndNormalizedBounds() {
        val lines = listOf(
            OcrLine("小林",.99f,OcrBox(200,180,400,240)),
            OcrLine("12:00",.99f,OcrBox(430,380,600,420)),
            OcrLine("周五在A302讨论",.99f,OcrBox(100,550,650,610)))
        val result = ScreenStructurer.structure(lines,1080,1920)
        val payload = ScreenContract.build(result,1080,1920,"sess-test","evt-test",
            OffsetDateTime.parse("2026-11-13T13:00:00+08:00"),"com.tencent.mm","微信",ZoneId.of("Asia/Shanghai"))
        assertTrue(payload.validate().isEmpty())
        assertEquals(1,payload.blocks.size)
        assertEquals("小林",payload.blocks.single().speaker)
        assertEquals("2026-11-13T12:00:00+08:00",payload.blocks.single().messageAt)
        assertEquals("周五在A302讨论",payload.blocks.single().text)
        assertTrue(payload.blocks.single().bbox!!.all { it in 0f..1000f })
        assertEquals(payload,ScreenContract.Payload.fromJson(payload.toJson()))
    }

    @Test fun wrappedMessagesKeepTheirBubbleSpeakerAndTimestamp() {
        fun line(text: String, x: Int, y: Int, width: Int) =
            OcrLine(text, .99f, OcrBox(x, y, x + width, y + 27))
        val lines = listOf(
            line("阿字", 320, 108, 80), line("11月28日 15:35", 274, 195, 176),
            line("不好意思我周日临时要加班，周日那顿先", 83, 250, 505),
            line("取消哈", 83, 287, 84), line("11月28日 15:38", 274, 661, 176),
            line("他家双人套餐188，一人一半吧，我到时", 143, 720, 493),
            line("转你", 143, 757, 55), line("好", 84, 822, 28))
        val result = ScreenStructurer.structure(lines, 720, 1280)
        val payload = ScreenContract.build(result, 720, 1280, "test-session", "test-event",
            OffsetDateTime.parse("2026-11-28T16:00:00+08:00"))
        assertEquals(3, payload.blocks.size)
        assertEquals("不好意思我周日临时要加班，周日那顿先取消哈", payload.blocks[0].text)
        assertEquals("他家双人套餐188，一人一半吧，我到时转你", payload.blocks[1].text)
        assertEquals("我", payload.blocks[1].speaker)
        val renamed = payload.withConversationNames("小桃", "阿宁")
        assertEquals("阿宁", renamed.pageTitle)
        assertEquals(listOf("阿宁", "小桃", "阿宁"), renamed.blocks.map { it.speaker })
        assertEquals(payload.blocks.map { it.messageAt }, renamed.blocks.map { it.messageAt })
        assertEquals(payload.blocks.map { it.bbox }, renamed.blocks.map { it.bbox })
    }

    @Test fun repeatedWordsAtDifferentKnownTimesAreNewEvidence() {
        CrossScreenDeduper.reset()
        val first=ScreenContract.Block("one","chat","小林","不来了","2026-11-13T12:00:00+08:00",null)
        assertEquals(1,CrossScreenDeduper.filter(listOf(first),"wx","项目组").blocks.size)
        assertTrue(CrossScreenDeduper.filter(listOf(first),"wx","项目组").blocks.isEmpty())
        assertEquals(1,CrossScreenDeduper.filter(listOf(first.copy(messageAt="2026-11-14T12:00:00+08:00")),"wx","项目组").blocks.size)
    }

    @Test fun avatarGlyphsDoNotBecomeMessagesOrSplitAWrappedReply() {
        fun line(text: String, left: Int, top: Int, right: Int, bottom: Int) =
            OcrLine(text, .99f, OcrBox(left, top, right, bottom))
        val lines = listOf(
            line("阿宁", 320, 108, 400, 135),
            line("11月28日 20:03", 274, 195, 450, 221),
            line("12月5日18:30以后有空，6日12:00也", 181, 239, 630, 269),
            line("二", 669, 245, 685, 263),
            line("行。", 177, 270, 226, 306),
            line("11月28日 20:06", 274, 613, 450, 639),
            line("我不吃辣，也不想排太久。", 77, 661, 388, 694),
            line("二", 33, 688, 45, 702),
            line("11月28日 20:07", 274, 735, 450, 761),
            line("二", 605, 782, 629, 806),
            line("11月28日 20:08", 274, 830, 450, 856),
            line("0", 83, 881, 98, 905),
        )
        val messages = ScreenStructurer.structure(lines, 720, 1280).messages
        assertEquals(listOf("12月5日18:30以后有空，6日12:00也行。", "我不吃辣，也不想排太久。", "二", "0"),
            messages.map { it.text })
        assertEquals(listOf("self", "peer", "self", "peer"), messages.map { it.role })
        assertEquals("11月28日 20:03", messages.first().time)
    }

    @Test fun tightContinuationAcceptsMissingPunctuationAndRaggedWrapping() {
        fun line(text: String, left: Int, top: Int, right: Int, bottom: Int) =
            OcrLine(text, .99f, OcrBox(left, top, right, bottom))
        val lines = listOf(
            line("阿宁", 320, 108, 400, 135),
            line("11月29日 20:01", 274, 195, 450, 221),
            line("好，那就20:45在杭州东站东广场碰头", 76, 409, 530, 442),
            line("你路上吃吗?我那会儿肯定饿了。", 105, 442, 498, 475),
            line("这条是下一条独立消息", 105, 502, 385, 535),
            line("11月29日 20:06", 274, 665, 450, 691),
            line("第二天晚上还是原来的车。12月2日", 169, 755, 598, 785),
            line("23:10从杭州东站出发去苏州站", 169, 787, 628, 817),
        )
        val messages = ScreenStructurer.structure(lines, 720, 1280).messages
        assertEquals(
            listOf(
                "好，那就20:45在杭州东站东广场碰头你路上吃吗?我那会儿肯定饿了。",
                "这条是下一条独立消息",
                "第二天晚上还是原来的车。12月2日23:10从杭州东站出发去苏州站",
            ),
            messages.map { it.text },
        )
        assertEquals(listOf("peer", "peer", "self"), messages.map { it.role })
    }
}
