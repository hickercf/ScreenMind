package cn.weiguang.app

import cn.weiguang.app.data.LocalEvent
import cn.weiguang.app.home.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.ZonedDateTime

class AuraFlowEngineTest {
    @Test fun partyUsesConfirmedDateAndKeepsUnresolvedDateUnscheduled() {
        val thursday = ZonedDateTime.parse("2026-11-26T16:30:00+08:00")
        fun agenda(scheduledAt: String?): HomeAgenda {
            val plan = JSONObject().put("title", "聚会").put("time", "周六 18:30")
            val state = JSONObject().put("plan", plan).put("scheduled_at", scheduledAt ?: JSONObject.NULL)
            val work = JSONObject().put("id", "party").put("state", state)
            return AuraFlowEngine.synthesize(emptyList(), emptyList(), listOf(work), LocalAuraMutationState()).agenda(thursday)
        }
        val dated = agenda("2026-11-28T18:30:00+08:00")
        assertTrue(dated.today.isEmpty())
        assertEquals("2026-11-28", dated.later.single().date.toString())
        assertEquals("18:30", dated.later.single().card.time)
        val undated = agenda(null)
        assertTrue(undated.today.isEmpty())
        assertEquals("日期待确认", undated.unscheduled.single().card.time)
        assertNull(undated.unscheduled.single().start(thursday.zone))
    }

    @Test fun cancelledChatDoesNotBorrowTheReplacementTime() {
        val cancelled = LocalEvent("test", eventId = "cancelled", sourceKind = "screenshot_ocr",
            eventType = "message", text = "周日那顿先取消哈\n我周一19:15可以")
        val unchanged = cancelled.copy(eventId = "unchanged", text = "周日18:30的聚会不能取消了")
        val explicitSchedule = cancelled.copy(eventId = "rescheduled", eventType = "schedule",
            occurredAt = "2026-11-30T11:15:00Z")
        val state = AuraFlowEngine.synthesize(listOf(cancelled, unchanged, explicitSchedule),
            emptyList(), emptyList(), LocalAuraMutationState())
        assertEquals(setOf("evt_unchanged", "evt_rescheduled"), state.events.map { it.id }.toSet())
    }

    @Test fun emptyDayDispatchesExploreAndAdoptsToTimeline() {
        val state = AuraFlowEngine.synthesize(emptyList(), emptyList(), emptyList(), LocalAuraMutationState())
        assertEquals(DayMode.EMPTY_EXPLORE, state.dayMode)
        assertEquals("sunny", state.weatherContext.mode)
        assertEquals(3, state.activeExplorePreset.stops.size)
    }

    @Test fun realCluesClassifyConnectorsAutoVerifyAndRelay() {
        val events = listOf(
            LocalEvent("srv|u1", eventId = "e1", sourceKind = "calendar", eventType = "schedule", text = "10:00 项目晨会需求对齐"),
            LocalEvent("srv|u1", eventId = "e2", sourceKind = "screenshot_ocr", eventType = "message", text = "周五14:30飞上海出差，周日回"),
            LocalEvent("srv|u1", eventId = "e3", sourceKind = "screenshot_ocr", eventType = "message", text = "15:00 外滩鹿园4人聚餐"),
            LocalEvent("srv|u1", eventId = "e4", sourceKind = "screenshot_ocr", eventType = "message", text = "20:00 恒隆广场买伴手礼领券")
        )
        val state = AuraFlowEngine.synthesize(events, emptyList(), emptyList(), LocalAuraMutationState())
        assertEquals(DayMode.ACTIVE_TIMELINE, state.dayMode)
        assertEquals(listOf(AuraCategory.OFFICE, AuraCategory.TRAVEL, AuraCategory.DINING, AuraCategory.SHOPPING), state.events.map { it.category })
        assertEquals(ConnectorState.GAP_SUGGESTION, state.events[0].connectorToNext?.connectorState)
        assertEquals(ConnectorState.CONFLICT_DASHED, state.events[1].connectorToNext?.connectorState)
        assertNotNull(state.crossDayRelay)
        assertEquals("return", state.crossDayRelay?.direction)
    }

    @Test fun jokeMisjudgmentAndZeroManualTicketConfirm() {
        val events = listOf(
            LocalEvent("srv|u1", eventId = "e1", sourceKind = "screenshot_ocr", eventType = "message", text = "走，明天09:00飞巴黎喝咖啡！"),
            LocalEvent("srv|u1", eventId = "e2", sourceKind = "screenshot_ocr", eventType = "message", text = "14:30 乘 MU5102 飞上海出差"),
            LocalEvent("srv|u1", eventId = "e3", sourceKind = "screenshot_ocr", eventType = "message", text = "航旅纵横：MU5102 已出票，登机口 B24")
        )
        val state = AuraFlowEngine.synthesize(events, emptyList(), emptyList(), LocalAuraMutationState())
        val joke = state.events.find { it.id == "evt_e1" }
        assertNotNull(joke)
        assertTrue(joke!!.isMisjudgment)

        val travel = state.events.find { it.id == "evt_e2" }
        assertNotNull(travel)
        assertEquals(LifecycleStage.CONFIRMED, travel!!.lifecycleStage)
        assertEquals("已出票", travel.badge)
    }

    @Test fun agendaUsesTheOccurrenceDateAndCaptureDayForRelativePlans() {
        val now = java.time.ZonedDateTime.parse("2026-11-23T14:00:00+08:00[Asia/Shanghai]")
        fun event(id: String, text: String, at: String? = null) = LocalEvent("test", eventId = id,
            text = text, occurredAt = at, capturedAt = "2026-11-23T01:00:00Z")
        val source = listOf(event("am", "上午10点开会"), event("pm", "项目评审", "2026-11-23T07:00:00Z"),
            event("trip", "下周五去成都，周日回"), event("unknown", "聚餐待定"),
            event("other", "今天 16:00 乘 CA1234 出差"), event("ticket", "MU5102 已出票"))
        val state = AuraFlowEngine.synthesize(source, emptyList(), emptyList(), LocalAuraMutationState())
        val day = state.agenda(now)
        assertEquals(listOf("evt_am"), day.past.map { it.id })
        assertEquals("15:00", day.today.first().card.time)
        assertEquals(listOf("2026-12-04", "2026-12-06"), day.later.map { it.date.toString() })
        assertTrue(day.unscheduled.any { it.card.id == "evt_unknown" && it.clock == null })
        assertEquals(LifecycleStage.PROPOSAL, day.today.last().card.lifecycleStage)
        assertTrue(day.today.last().card.travelPlans.isEmpty())
        assertTrue(state.agenda(now.plusDays(1)).today.isEmpty())
    }

    @Test fun calendarMeetingStaysInFocusUntilItsEnd() {
        val now = java.time.ZonedDateTime.parse("2026-11-23T14:30:00+08:00[Asia/Shanghai]")
        val event = LocalEvent("test", text = "团队会议\n11-23 14:00 — 11-23 15:00", sourceKind = "calendar",
            occurredAt = "2026-11-23T06:00:00Z")
        val state = AuraFlowEngine.synthesize(listOf(event), emptyList(), emptyList(), LocalAuraMutationState())
        assertEquals(15, state.agenda(now).today.single().end?.hour)
        assertEquals(1, state.agenda(now.plusMinutes(30)).past.size)
    }

    @Test fun selectedVenueUpdatesAgendaFromEachSyncedSnapshot() {
        val now = ZonedDateTime.parse("2026-11-29T16:00:00+08:00")
        val wire = JSONObject(
            """
            {
              "nativeState":{"events":[{
                "id":"dinner","category":"DINING","lifecycleStage":"CONFIRMED",
                "title":"晚饭（杭州东站附近，店未定）","subtitle":"杭州东站",
                "timing":{"startAt":"2026-12-01T21:10:00+08:00"},
                "scheduleDetails":{"recommendation":{"kind":"restaurant","city":"杭州","near":"杭州东站"}}
              }]},
              "homeContext":{"cityOptions":[],"weather":{},"places":{},"commutes":[]}
            }
            """.trimIndent()
        )
        fun agendaCard() = AuraFlowState.fromJson(wire).agenda(now).later.single().card
        val rawCard = agendaCard()
        assertEquals("晚饭（杭州东站附近，店未定）", rawCard.title)
        assertEquals("杭州东站", rawCard.subtitle)

        val places = wire.getJSONObject("homeContext").getJSONObject("places")
        places.put("dinner", JSONObject().put("placeId", "saved").put("name", "家常菜馆"))
        val selected = agendaCard()
        assertEquals("晚饭（杭州东站附近）", selected.title)
        assertEquals("家常菜馆", selected.subtitle)
        assertEquals(rawCard.scheduledAt, selected.scheduledAt)
        assertEquals(rawCard.scheduleDetails, selected.scheduleDetails)
        val place = HomePlace("saved", "家常菜馆", "")
        for (pending in listOf("待推荐", "找备选", "待备选")) {
            val alternativeTitle = rawCard.copy(title = "杭州晚饭（店未定，$pending）")
            assertEquals("杭州晚饭", alternativeTitle.withSelectedVenue(place).title)
        }

        places.getJSONObject("dinner").put("name", "另一家菜馆")
        assertEquals("晚饭（杭州东站附近）", agendaCard().title)
        assertEquals("另一家菜馆", agendaCard().subtitle)
        places.remove("dinner")
        assertEquals(rawCard, agendaCard())
    }

    @Test fun selectedVenuePreservesMeaningfulTitleText() {
        val raw = AuraFlowState.fromJson(JSONObject(
            """
            {"events":[{"id":"stay","title":"杭州入住（高铁到达后） (未订、待推荐)",
              "scheduleDetails":{"recommendation":{"kind":"hotel","city":"杭州","near":"杭州东站"}}}]}
            """.trimIndent()
        )).events.single()
        val place = HomePlace("chosen", "东站旅馆", "车站东广场")
        val selected = raw.withSelectedVenue(place)
        assertEquals("杭州入住（高铁到达后）", selected.title)
        assertEquals("东站旅馆", selected.subtitle)
        assertEquals("杭州入住（高铁到达后）", selected.withSelectedVenue(place).title)
        val mixedTitle = raw.copy(title = "杭州入住（高铁到达后，先放行李）")
        assertEquals(mixedTitle.title, mixedTitle.withSelectedVenue(place).title)
        val mixedStatus = raw.copy(title = "杭州入住 (待备选, 杭州东站附近; 靠东广场, 酒店未定)")
        assertEquals("杭州入住 (杭州东站附近; 靠东广场)", mixedStatus.withSelectedVenue(place).title)
        val ordinary = raw.copy(scheduleDetails = null)
        assertEquals(ordinary, ordinary.withSelectedVenue(place))
    }

    @Test fun syncedAgendaUsesStructuredEndAndAllDayDates() {
        val now = java.time.ZonedDateTime.parse("2026-11-23T14:30:00+08:00[Asia/Shanghai]")
        val state = AuraFlowState.fromJson(JSONObject(
            """
            {"events": [
              {"id":"meeting","category":"OFFICE","lifecycleStage":"CONFIRMED","title":"评审会议",
               "timing":{"startAt":"2026-11-23T06:00:00Z","endAt":"2026-11-23T07:00:00Z","allDay":false}},
              {"id":"all-day","category":"OFFICE","lifecycleStage":"CONFIRMED","title":"展览",
               "timing":{"startAt":"2026-11-23T00:00:00+09:00","endAt":"2026-11-24T00:00:00+09:00","allDay":true}}
            ]}
            """.trimIndent()
        ))
        val today = state.agenda(now).today.associateBy { it.card.id }
        assertEquals(15, today.getValue("meeting").end?.hour)
        assertEquals("全天", today.getValue("all-day").card.time)
        assertEquals(null, today.getValue("all-day").start(now.zone))
        assertTrue(state.agenda(now.plusDays(1)).today.isEmpty())
    }

    @Test fun serverSduiJsonRoundTripParsesCleanly() {
        val raw = JSONObject(
            """
            {
              "protocolVersion": "2.4.0",
              "dayMode": "ACTIVE_TIMELINE",
              "showcaseMode": true,
              "activeTheme": "travel",
              "weatherContext": {"mode": "rainy", "label": "细雨微凉 15°C", "city": "上海"},
              "exploreIndex": 1,
              "archivedEvents": [{"id": "a1", "time": "09:00", "endTime": "09:45", "title": "晨会", "summary": "已完成"}],
              "events": [
                {
                  "id": "evt_1",
                  "category": "TRAVEL",
                  "themeKey": "travel",
                  "lifecycleStage": "PROPOSAL",
                  "time": "14:30",
                  "title": "北京 → 上海",
                  "subtitle": "待拍板",
                  "badge": "待拍板",
                  "connectorToNext": {"connectorState": "CONFLICT_DASHED", "label": "衔接紧张", "actionLabel": "一键顺延 30m"}
                }
              ],
              "stats": {"negativeFeedbackCount": 2, "realEventCount": 3}
            }
            """.trimIndent()
        )
        val parsed = AuraFlowState.fromJson(raw)
        assertTrue(parsed.fromServer)
        assertEquals(DayMode.ACTIVE_TIMELINE, parsed.dayMode)
        assertEquals("rainy", parsed.weatherContext.mode)
        assertEquals(1, parsed.archivedEvents.size)
        assertEquals(ConnectorState.CONFLICT_DASHED, parsed.events.first().connectorToNext?.connectorState)
        assertEquals(2, parsed.negativeFeedbackCount)
    }

    @Test fun travelAgentTripStateSynthesizesLegsRelayDisruptionsAndDeepLinks() {
        val work = JSONObject(
            """
            {
              "id": "w_travel_1",
              "title": "沪杭苏三日游",
              "subagent_id": "travel",
              "memory_version": 1,
              "state": {
                "trip": {
                  "title": "沪杭苏三日游",
                  "origin_city": "上海",
                  "destinations": ["杭州", "苏州"],
                  "legs": [
                    {
                      "id": "leg_out",
                      "direction": "outbound",
                      "mode": "rail",
                      "service_no": "G7305",
                      "carrier": "高铁",
                      "origin_station": "上海虹桥",
                      "destination_station": "杭州东站",
                      "depart_at": "2026-12-01T19:40:00+08:00",
                      "arrive_at": "2026-12-01T20:35:00+08:00",
                      "crosses_midnight": false,
                      "seat": "05车08F",
                      "status": "booked"
                    },
                    {
                      "id": "leg_ret",
                      "direction": "return",
                      "mode": "rail",
                      "service_no": "G7312",
                      "carrier": "高铁",
                      "origin_station": "苏州站",
                      "destination_station": "上海虹桥",
                      "depart_at": "2026-12-03T18:10:00+08:00",
                      "crosses_midnight": false,
                      "status": "planned"
                    }
                  ],
                  "stays": [
                    {
                      "id": "stay_hz",
                      "name": "杭州东站全季酒店",
                      "city": "杭州",
                      "address": "上城区天城路88号",
                      "check_in": "2026-12-01T21:30:00+08:00",
                      "late_check_in": true
                    }
                  ],
                  "activities": [
                    {
                      "id": "act_westlake",
                      "kind": "scenic",
                      "title": "杭州西湖集合",
                      "city": "杭州",
                      "place": "西湖断桥",
                      "start_at": "2026-12-02T11:30:00+08:00",
                      "is_outdoor": true,
                      "status": "disrupted"
                    }
                  ],
                  "disruptions": [
                    {
                      "id": "dis_rain",
                      "kind": "weather",
                      "severity": "high",
                      "affected_item_id": "act_westlake",
                      "summary": "杭州中雨预警 · 户外西湖建议切换室内 B 计划",
                      "plan_b_title": "切换至浙江美术馆室内特展",
                      "plan_b_venue": "浙江美术馆",
                      "plan_b_address": "南山路138号",
                      "plan_b_action": "replace_indoor"
                    }
                  ],
                  "checklist": [
                    {"id": "chk_1", "category": "id_doc", "label": "携带身份证", "checked": false}
                  ],
                  "weather_brief": {
                    "杭州": {"city": "杭州", "weather": "中雨", "temperature_c": 13, "is_adverse": true, "adverse_reason": "中雨"}
                  },
                  "deep_links": [
                    {"type": "AMAP_NAV", "target_id": "stay_hz", "label": "导航到酒店", "uri": "androidamap://poi?keywords=全季", "fallback_url": "https://uri.amap.com/search?keyword=全季"}
                  ]
                }
              }
            }
            """.trimIndent()
        )
        assertEquals(AuraCategory.TRAVEL, AuraFlowEngine.classifyCategory("三日安排", "travel"))
        val state = AuraFlowEngine.synthesize(emptyList(), emptyList(), listOf(work), LocalAuraMutationState())
        assertEquals(4, state.events.size)
        val outbound = state.events.find { it.id == "work_w_travel_1_trip_leg_leg_out" }
        assertNotNull(outbound)
        assertEquals(LifecycleStage.CONFIRMED, outbound!!.lifecycleStage)
        assertTrue(outbound.reminderStrip!!.text.contains("身份证"))
        assertNotNull(state.crossDayRelay)
        assertEquals("return", state.crossDayRelay?.direction)

        val westlake = state.events.find { it.id == "work_w_travel_1_trip_act_act_westlake" }
        assertNotNull(westlake)
        assertEquals(ConnectorState.ALERT_PULSE, westlake!!.connectorToNext?.connectorState)
        assertEquals(1, westlake.connectorToNext?.planBOptions?.size)
        assertEquals("切换至浙江美术馆室内特展", westlake.connectorToNext?.planBOptions?.first()?.title)

        val stay = state.events.find { it.id == "work_w_travel_1_trip_stay_stay_hz" }
        assertNotNull(stay)
        assertEquals(1, stay!!.deepLinks.size)
        assertEquals("AMAP_NAV", stay.deepLinks.first().type)
        assertEquals("https://uri.amap.com/search?keyword=全季", stay.deepLinks.first().fallbackUrl)
    }

    @Test fun parsesLiveMascotStatePlanBOptionsDeepLinksAndLearningStats() {
        val timelineWire = JSONObject(
            """
            {
              "dayMode": "ACTIVE_TIMELINE",
              "ambientHeader": {"mascotState": "ALERTING"},
              "timelineEvents": [
                {
                  "eventId": "evt_1",
                  "connectorToNext": {
                    "style": "ALERT_PULSE",
                    "label": "暴雨预警 · 建议切换室内方案",
                    "planBOptions": [
                      {
                        "id": "pb_1",
                        "actionId": "APPLY_PLAN_B",
                        "title": "切换至室内博物馆",
                        "subtitle": "步行 6 分钟 · 室内恒温",
                        "kind": "replace_indoor",
                        "payload": {"eventId": "evt_1", "choice": "replace_indoor"}
                      }
                    ]
                  }
                }
              ],
              "nativeState": {
                "dayMode": "ACTIVE_TIMELINE",
                "events": [
                  {
                    "id": "evt_1",
                    "category": "EXPLORE",
                    "lifecycleStage": "CONFIRMED",
                    "time": "14:00",
                    "title": "西湖漫步",
                    "subtitle": "户外"
                  }
                ]
              }
            }
            """.trimIndent()
        )
        val parsed = AuraFlowState.fromJson(timelineWire)
        assertEquals(MascotState.ALERTING, parsed.mascotState)
        val card = parsed.events.single()
        assertEquals(ConnectorState.ALERT_PULSE, card.connectorToNext?.connectorState)
        assertEquals("pb_1", card.connectorToNext?.planBOptions?.single()?.id)

        val detailWire = JSONObject(
            """
            {
              "deepLinks": [
                {"type": "AMAP_NAV", "label": "高德导航", "uri": "androidamap://poi?keywords=西湖", "fallbackUrl": "https://uri.amap.com/search?keyword=西湖"},
                {"type": "CALENDAR_INSERT", "label": "写入日历", "uri": "content://com.android.calendar/events"}
              ]
            }
            """.trimIndent()
        )
        val links = AuraDeepLink.listFromDetail(detailWire)
        assertEquals(2, links.size)
        assertEquals("AMAP_NAV", links[0].type)
        assertEquals("CALENDAR_INSERT", links[1].type)

        val learning = LearningStats.fromJson(
            JSONObject(
                """
                {
                  "totalDismissed": 5,
                  "suppressedPatternsCount": 2,
                  "suppressedActiveCardsCount": 1,
                  "precisionGainPct": 18,
                  "noiseThreshold": 1.6,
                  "rules": [
                    {"pattern": "喝咖啡", "kind": "keyword", "weight": 0.9, "hits": 3}
                  ]
                }
                """.trimIndent()
            )
        )
        assertEquals(5, learning.totalDismissed)
        assertEquals(18, learning.precisionGainPct)
        assertEquals("喝咖啡", learning.rules.single().pattern)
    }
}
