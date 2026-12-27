package com.chronocapsule

import com.chronocapsule.ocr.OcrBox
import com.chronocapsule.ocr.OcrLine
import com.chronocapsule.struct.ScreenStructurer
import org.junit.Assert.assertEquals
import org.junit.Test

class OcrHardeningTest {

    private fun line(text: String, left: Int, top: Int, right: Int, bottom: Int, score: Float = 0.99f) =
        OcrLine(text, score, OcrBox(left, top, right, bottom))

    @Test
    fun filtersDecorativeSymbolsStatusBarBleedAndWideAvatarArtifacts() {
        val lines = listOf(
            line("5G", 580, 110, 625, 134),
            line("100%", 640, 110, 695, 134),
            line("阿宁", 320, 118, 400, 148),
            line("11月28日 20:03", 274, 195, 450, 221),
            line("···", 335, 224, 385, 240),
            line("12月5日18:30以后有空，6日12:00也", 181, 245, 630, 275),
            line("二", 654, 250, 696, 276),
            line("行。", 177, 278, 226, 312),
            line("□", 48, 412, 66, 430),
            line("我不吃辣，也不想排太久。", 77, 460, 388, 493),
            line("二", 640, 480, 660, 498, score = 0.62f),
            line("—", 240, 520, 480, 536),
        )
        val result = ScreenStructurer.structure(lines, 720, 1280)
        assertEquals("阿宁", result.title)
        assertEquals(
            listOf("12月5日18:30以后有空，6日12:00也行。", "我不吃辣，也不想排太久。"),
            result.messages.map { it.text }
        )
        assertEquals(listOf("self", "peer"), result.messages.map { it.role })
    }

    @Test
    fun assignsWidePeerBubbleAndEarlyWrappedSelfTailToCorrectSpeaker() {
        val lines = listOf(
            line("周末聚餐(4)", 260, 108, 460, 138),
            line("11月28日 20:00", 274, 190, 450, 216),
            line("阿宁", 82, 238, 138, 260),
            // Wide peer bubble slightly past screen midpoint (centerX = 365 > 360) after explicit speaker name
            line("我周五下班18:40从国贸出发过去大概二十分钟左右应该能赶上", 90, 276, 640, 310),
            // Narrower self bubble that breaks before 39% width with short wrapped tail "行。"
            line("那我们先订19:10", 390, 360, 628, 392),
            line("行。", 392, 396, 440, 428),
            line("小桃", 82, 460, 138, 482),
            line("好呀，我也没问题", 90, 498, 340, 530),
        )
        val result = ScreenStructurer.structure(lines, 720, 1280)
        assertEquals("group", result.chatType)
        assertEquals(4, result.memberCount)
        assertEquals(
            listOf(
                "我周五下班18:40从国贸出发过去大概二十分钟左右应该能赶上",
                "那我们先订19:10行。",
                "好呀，我也没问题",
            ),
            result.messages.map { it.text }
        )
        assertEquals(listOf("peer", "self", "peer"), result.messages.map { it.role })
        assertEquals(listOf("阿宁", "self", "小桃"), result.messages.map { it.user })
    }

    @Test
    fun keepsExpressiveSinglePunctuationRepliesInsideMessageColumn() {
        val lines = listOf(
            line("阿宁", 320, 108, 400, 135),
            line("？", 92, 260, 120, 292),
            line("好！", 590, 340, 636, 372),
        )
        val result = ScreenStructurer.structure(lines, 720, 1280)
        assertEquals(listOf("？", "好！"), result.messages.map { it.text })
        assertEquals(listOf("peer", "self"), result.messages.map { it.role })
    }
}
