"""Unit tests for the AuraFlow Home SDUI generator and authenticated API."""
import os
import sqlite3
from contextlib import closing
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend import auraflow_contract, main
from backend.home_timing import ZONE


class HomeSduiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_db = os.environ.get("WEIGUANG_DB")
        os.environ["WEIGUANG_DB"] = self.temp.name + "/home_sdui.sqlite3"
        main.ATTEMPTS.clear()
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.alice = self.register("alice_home")
        self.bob = self.register("bob_home")

    def tearDown(self):
        self.client.__exit__(None, None, None)
        if self.previous_db is None:
            os.environ.pop("WEIGUANG_DB", None)
        else:
            os.environ["WEIGUANG_DB"] = self.previous_db
        self.temp.cleanup()

    def register(self, username):
        resp = self.client.post("/v1/auth/register", json={"username": username, "password": "test-password-123"})
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()

    def req(self, user, method, path, data=None):
        return self.client.request(method, path, json=data, headers={"Authorization": "Bearer " + user["access_token"]})

    def add_event(self, user, text, source_kind="screenshot_ocr", event_type="message", **extra):
        payload = {
            "event_id": str(uuid4()),
            "revision": 1,
            "event_type": event_type,
            "source_kind": source_kind,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "payload": {"text": text},
            **extra,
        }
        resp = self.req(user, "POST", "/v1/events", payload)
        self.assertEqual(resp.status_code, 200, resp.text)
        return payload

    def test_cancellation_message_stays_in_clues_without_borrowing_later_time(self):
        cancelled = self.add_event(self.alice, "周日那顿先取消哈\n我周一19:15可以")
        unchanged = self.add_event(self.alice, "周日18:30的聚会不能取消了")
        explicit_schedule = self.add_event(self.alice, "周日那顿先取消哈\n我周一19:15可以",
                                           event_type="schedule", occurred_at="2026-11-30T19:15:00+08:00")
        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        sources = {card["sourceEventId"] for card in doc["events"]}
        self.assertEqual(sources, {unchanged["event_id"], explicit_schedule["event_id"]})
        clues = self.req(self.alice, "GET", "/v1/events").json()["items"]
        self.assertIn(cancelled["event_id"], {event["event_id"] for event in clues})

    def test_wrapped_cancellation_does_not_borrow_another_speakers_text(self):
        from backend.home_sdui import _build_card_from_event

        blocks = [
            {"speaker": "阿宁", "message_at": "2026-11-28T15:35:00+08:00", "text": "周日那顿先"},
            {"speaker": "阿宁", "message_at": "2026-11-28T15:35:00+08:00", "text": "取消哈"},
            {"speaker": "小桃", "message_at": "2026-11-28T15:36:00+08:00", "text": "我周一19:15可以"},
        ]
        event = {"event_id": "test", "revision": 1, "source_kind": "screenshot_ocr", "event_type": "message",
                 "payload": {"text": "\n".join(block["text"] for block in blocks), "screen": {"blocks": blocks}}}
        self.assertIsNone(_build_card_from_event(event))
        blocks[1]["speaker"] = "小桃"
        self.assertIsNotNone(_build_card_from_event(event))

    def test_empty_day_dispatches_explore_and_adopts_to_timeline(self):
        # Empty day -> EMPTY_EXPLORE
        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        self.assertEqual(doc["dayMode"], "EMPTY_EXPLORE")
        self.assertEqual(doc["weatherContext"]["mode"], "sunny")
        self.assertEqual(doc["exploreIndex"], 0)

        # Switch weather to rainy & cycle inspiration
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {"action": "set_weather", "weather": "rainy"}).json()
        self.assertEqual(doc["weatherContext"]["mode"], "rainy")
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {"action": "cycle_explore"}).json()
        self.assertEqual(doc["exploreIndex"], 1)

        # Adopt micro-itinerary -> switches to ACTIVE_TIMELINE with 3 confirmed EXPLORE cards
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {"action": "adopt_explore"}).json()
        self.assertEqual(doc["dayMode"], "ACTIVE_TIMELINE")
        self.assertEqual(len(doc["events"]), 3)
        self.assertTrue(all(e["category"] == "EXPLORE" and e["lifecycleStage"] == "CONFIRMED" for e in doc["events"]))

        # Account isolation: Bob still sees EMPTY_EXPLORE
        bob_doc = self.req(self.bob, "GET", "/v1/home/sdui").json()
        self.assertEqual(bob_doc["dayMode"], "EMPTY_EXPLORE")
        self.assertEqual(len(bob_doc["events"]), 0)

    def test_real_clues_classify_connectors_auto_verify_and_cross_day_relay(self):
        # 10:00 morning meeting (confirmed via calendar) + 14:30 travel proposal with return intent + 15:00 dining (conflict < 50m)
        self.add_event(self.alice, "10:00 项目晨会需求对齐", source_kind="calendar", event_type="schedule")
        travel_ev = self.add_event(self.alice, "今天14:30乘MU5102飞上海出差，明天09:00回")
        self.add_event(self.alice, "15:00 外滩鹿园4人聚餐")
        self.add_event(self.alice, "20:00 恒隆广场买伴手礼领券")

        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        self.assertEqual(doc["dayMode"], "ACTIVE_TIMELINE")
        cats = [e["category"] for e in doc["events"]]
        self.assertEqual(cats, ["OFFICE", "TRAVEL", "DINING", "SHOPPING"])

        # Gap between 10:00 and 14:30 is 4.5h -> GAP_SUGGESTION
        self.assertEqual(doc["events"][0]["connectorToNext"]["connectorState"], "GAP_SUGGESTION")
        # Gap between 14:30 and 15:00 is 30m -> CONFLICT_DASHED
        self.assertEqual(doc["events"][1]["connectorToNext"]["connectorState"], "CONFLICT_DASHED")
        # Cross-day relay detected from "周日回"
        self.assertIsNotNone(doc["crossDayRelay"])
        self.assertEqual(doc["crossDayRelay"]["direction"], "return")

        # Resolve conflict -> shifts dining by 30m and turns connector to NORMAL_SOLID
        travel_id = f"evt_{travel_ev['event_id']}"
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "resolve_conflict", "card_id": travel_id, "shift_minutes": 30
        }).json()
        t_card = next(e for e in doc["events"] if e["id"] == travel_id)
        self.assertEqual(t_card["connectorToNext"]["connectorState"], "NORMAL_SOLID")
        d_card = next(e for e in doc["events"] if e["category"] == "DINING")
        self.assertEqual(d_card["time"], "15:30")

        # Zero-manual SMS/ticket auto-verification: add an OCR ticket confirmation clue
        receipt = self.add_event(self.alice, "航旅纵横：MU5102 已出票，登机口 B24 座位 14A")
        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        t_card = next(e for e in doc["events"] if e["id"] == travel_id)
        self.assertEqual(t_card["lifecycleStage"], "CONFIRMED")
        self.assertEqual(t_card["badge"], "已出票")
        self.assertEqual(len([c for c in doc["events"] if c["category"] == "TRAVEL"]), 1)
        self.assertIsNone(doc["crossDayRelay"]["ticketSourceEventId"])
        self.assertEqual(self.req(self.alice, "GET", f"/api/v1/events/{travel_id}/detail").json()["source"],
                         {"eventId": travel_ev["event_id"], "revision": 1, "receiptEventId": receipt["event_id"]})
        self.assertEqual(len(self.req(self.alice, "GET", "/v1/events").json()["items"]), 5)
        today = datetime.now(ZONE).date()
        current = self.read_day(today.isoformat())
        anchor, = current["multiDayAnchors"]
        next_day = today + timedelta(days=1)
        self.assertEqual(anchor["targetDate"], next_day.isoformat())
        relay, = self.read_day(next_day.isoformat())["timelineEvents"]
        self.assertEqual(relay["eventId"], anchor["targetEventId"])
        self.assertEqual(relay["tripGroupId"], anchor["tripGroupId"])
        self.assertEqual(relay["timing"]["startAt"], f"{next_day.isoformat()}T09:00:00+08:00")

    def test_misjudgment_swipe_dismiss_records_negative_feedback(self):
        joke = self.add_event(self.alice, "走，明天09:00飞巴黎喝咖啡！")
        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        joke_card = next(e for e in doc["events"] if e["id"] == f"evt_{joke['event_id']}")
        self.assertTrue(joke_card.get("isMisjudgment"))

        # Dismiss via swipe -> removed from timeline and feedback recorded
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "dismiss_misjudgment",
            "card_id": joke_card["id"],
            "reason": "group_chat_joke",
        }).json()
        self.assertFalse(any(e["id"] == joke_card["id"] for e in doc["events"]))
        self.assertEqual(doc["stats"]["negativeFeedbackCount"], 1)

        fb = self.req(self.alice, "GET", "/v1/home/sdui/feedback").json()["items"]
        self.assertEqual(len(fb), 1)
        self.assertEqual(fb[0]["source_event_id"], joke["event_id"])
        self.assertEqual(fb[0]["reason"], "group_chat_joke")

        # Bob cannot see Alice's feedback
        bob_fb = self.req(self.bob, "GET", "/v1/home/sdui/feedback").json()["items"]
        self.assertEqual(bob_fb, [])

    def test_showcase_lifecycle_checklist_and_plan_b(self):
        # Load showcase
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "simulate_scenario", "scenario": "load_showcase"
        }).json()
        self.assertTrue(doc["showcaseMode"])
        self.assertEqual(len(doc["events"]), 4)
        self.assertEqual(len(doc["archivedEvents"]), 1)

        # Slide-to-confirm travel card
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "confirm_card", "card_id": "evt_travel_outbound"
        }).json()
        travel = next(e for e in doc["events"] if e["id"] == "evt_travel_outbound")
        self.assertEqual(travel["lifecycleStage"], "CONFIRMED")
        self.assertEqual(travel["badge"], "已出票")

        # Toggle shopping checklist -> updates progress badge 1/3
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "toggle_checklist", "card_id": "evt_shopping_plaza66", "item_idx": 0
        }).json()
        shop = next(e for e in doc["events"] if e["id"] == "evt_shopping_plaza66")
        self.assertEqual(shop["badge"], "1/3")
        self.assertTrue(shop["checklist"][0]["done"])

        # Trigger emergency alert & apply Plan B (switch to HSR G14)
        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "simulate_scenario", "scenario": "emergency_alert"
        }).json()
        travel = next(e for e in doc["events"] if e["id"] == "evt_travel_outbound")
        self.assertEqual(travel["connectorToNext"]["connectorState"], "ALERT_PULSE")

        doc = self.req(self.alice, "POST", "/v1/home/sdui/actions", {
            "action": "apply_plan_b", "card_id": "evt_travel_outbound", "choice": "switch_hsr"
        }).json()
        travel = next(e for e in doc["events"] if e["id"] == "evt_travel_outbound")
        self.assertEqual(travel["connectorToNext"]["connectorState"], "NORMAL_SOLID")
        self.assertIn("G14", travel["title"])

    def test_live_actions_use_source_and_survive_showcase(self):
        ev = self.add_event(self.alice, "下周五去成都，周日回")
        self.add_event(self.alice, "航班 MU5102 已出票")
        self.add_event(self.alice, "坐标 31.1,121.0", source_kind="location", event_type="location")
        path = "/v1/home/sdui"
        card_id = "evt_" + ev["event_id"]
        doc = self.req(self.alice, "GET", path).json()
        card = next(c for c in doc["events"] if c["id"] == card_id)
        self.assertEqual(card["lifecycleStage"], "PROPOSAL")
        self.assertNotIn("plans", card)
        self.assertEqual(doc["crossDayRelay"]["sourceEventId"], ev["event_id"])
        self.assertEqual(len(doc["events"]), 2)
        def action(name, **fields):
            return self.req(self.alice, "POST", path + "/actions", {"action": name, **fields}).json()

        action("simulate_scenario", scenario="load_showcase")
        result = self.req(self.alice, "POST", path + "/actions?live=true",
                          {"action": "confirm_card", "card_id": card_id}).json()
        updated = next(c for c in result["events"] if c["id"] == card_id)
        self.assertEqual(updated["title"], card["title"])
        self.assertEqual(updated["badge"], "已确认")
        self.assertTrue(self.req(self.alice, "GET", path).json()["showcaseMode"])
        restored = action("simulate_scenario", scenario="exit_showcase")
        self.assertEqual(next(c for c in restored["events"] if c["id"] == card_id)["lifecycleStage"], "CONFIRMED")
        finished = action("complete_card", card_id=card_id)
        self.assertEqual(next(c for c in finished["events"] if c["id"] == card_id)["lifecycleStage"], "ARCHIVED")
        self.assertEqual(self.req(self.bob, "POST", path + "/actions",
                                  {"action": "complete_card", "card_id": card_id}).status_code, 404)

    def test_cloud_agent_works_surface_on_home_sdui(self):
        # Create a real Cloud Agent schedule work and submit an event
        ev = self.add_event(
            self.alice,
            '{"schedule_changes":[{"id":"demo_meet","title":"项目评审","at":"2026-12-10T16:00:00+08:00"}]}',
            source_kind="manual",
            event_type="schedule",
        )
        work_resp = self.req(self.alice, "POST", "/v1/agent/works", {
            "event_id": str(uuid4()),
            "title": "评审日程",
            "subagent_id": "schedule",
        })
        self.assertEqual(work_resp.status_code, 201, work_resp.text)
        work_id = work_resp.json()["work"]["id"]

        task_resp = self.req(self.alice, "POST", "/v1/agent/tasks", {
            "request_id": str(uuid4()),
            "work_id": work_id,
            "instruction": "整理评审日程",
            "events": [{"event_id": ev["event_id"], "revision": 1}],
        })
        self.assertEqual(task_resp.status_code, 202, task_resp.text)
        task_id = task_resp.json()["task"]["id"]

        # Wait briefly for mock worker to produce waiting_input proposal
        import time
        task = None
        for _ in range(30):
            task = self.req(self.alice, "GET", f"/v1/agent/tasks/{task_id}").json()["task"]
            if task["status"] == "waiting_input":
                break
            time.sleep(0.05)
        self.assertEqual(task["status"], "waiting_input")

        # Home SDUI should surface the waiting_input proposal card!
        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        self.assertTrue(any(e.get("sourceTaskId") == task_id and e["lifecycleStage"] == "PROPOSAL" for e in doc["events"]))

        # Confirm the Agent state proposal -> Home SDUI now surfaces the CONFIRMED schedule card!
        inter = task["interaction"]
        resp = self.req(self.alice, "POST", f"/v1/agent/tasks/{task_id}/responses", {
            "event_id": str(uuid4()),
            "expected_revision": task["revision"],
            "output_version": inter["output_version"],
            "kind": "accept_state",
            "proposal_id": inter["proposal_id"],
        })
        self.assertEqual(resp.status_code, 202, resp.text)
        for _ in range(30):
            work = self.req(self.alice, "GET", f"/v1/agent/works/{work_id}").json()["work"]
            if work["memory_version"] >= 1:
                break
            time.sleep(0.05)

        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        confirmed = [e for e in doc["events"] if e.get("sourceWorkId") == work_id and e["lifecycleStage"] == "CONFIRMED"]
        self.assertTrue(len(confirmed) >= 1)
        self.assertEqual(confirmed[0]["title"], "项目评审")


    def read_day(self, day):
        res = self.req(self.alice, "GET", f"/api/v1/home/timeline?date={day}&clientCapabilities=ANDROID_COMPAT")
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_wire_shared_time_continues_on_ongoing_card_until_end(self):
        start, end = "2035-06-01T09:30:00-07:00", "2035-06-01T10:30:00-07:00"
        event = self.add_event(self.alice, "评审会议", source_kind="calendar", event_type="schedule",
                               occurred_at=start, ended_at=end)
        eid = "evt_" + event["event_id"]
        self.add_event(self.alice, "下一个会议", source_kind="calendar", event_type="schedule",
                       occurred_at="2035-06-02T02:00:00+08:00")
        self.add_event(self.alice, "展览全天", source_kind="calendar", event_type="schedule", all_day=True,
                       occurred_at="2035-06-02T00:00:00+09:00", ended_at="2035-06-03T00:00:00+09:00")
        self.add_event(self.alice, "次日另一个会议", source_kind="calendar", event_type="schedule",
                       occurred_at="2035-06-03T01:00:00+08:00")
        self.assertEqual(self.read_day("2035-06-01")["dayMode"], "EMPTY_EXPLORE")
        scheduled = self.read_day("2035-06-02")["timelineEvents"]
        connector = next(c for c in scheduled if c["eventId"] == eid)["connectorToNext"]
        self.assertEqual((connector["style"], connector["label"]), ("CONFLICT_DASHED", "间隔 30 分钟 · 衔接紧张"))

        with patch.object(auraflow_contract, "home_now", return_value=datetime(2035, 6, 2, 0, 45, tzinfo=ZONE)):
            home = self.read_day("2035-06-02")
        focus = home["nowFocusCard"]
        self.assertEqual((home["timezone"], focus["eventId"], focus["timeDisplay"]), ("UTC+08:00", eid, "00:30"))
        self.assertEqual((focus["timeStatus"], focus["countdownTargetIso"]), ("IN_PROGRESS", end))
        actual_timing = {"startAt": start, "endAt": end, "durationMinutes": 60, "allDay": False, "completedAt": None}
        detail = self.req(self.alice, "GET", f"/api/v1/events/{eid}/detail").json()
        native = next(c for c in home["nativeState"]["events"] if c["id"] == eid)
        self.assertEqual([focus["timing"], detail["timing"], native["timing"]], [actual_timing] * 3)
        all_day = next(c for c in home["timelineEvents"] if c["title"] == "展览全天")
        self.assertEqual((all_day["timeDisplay"], all_day["timing"]["durationMinutes"]), ("全天", None))
        self.assertTrue(all_day["timing"]["allDay"])

    def test_home_source_reads_do_not_acquire_the_write_lock(self):
        event = self.add_event(self.alice, "日程资料", source_kind="manual", event_type="note")
        with closing(sqlite3.connect(main.database_path())) as writer, writer:
            writer.execute("BEGIN IMMEDIATE")
            listed = self.req(self.alice, "GET", "/v1/events")
            self.assertEqual(listed.status_code, 200, listed.text)
            self.assertEqual([item["event_id"] for item in listed.json()["items"]], [event["event_id"]])
            decisions = self.req(self.alice, "GET", "/v1/decisions")
            self.assertEqual(decisions.status_code, 200, decisions.text)

    def test_calendar_import_projects_legacy_range_with_original_offset(self):
        event = self.add_event(self.alice, "会议\n12-31 23:55 — 01-01 00:25",
                               source_kind="calendar", event_type="schedule",
                               occurred_at="2035-12-31T15:55:00Z")
        eid = "evt_" + event["event_id"]
        previous, = self.read_day("2035-12-31")["timelineEvents"]
        next_day, = self.read_day("2036-01-01")["timelineEvents"]
        detail = self.req(self.alice, "GET", f"/api/v1/events/{eid}/detail").json()
        self.assertEqual(previous["timing"], next_day["timing"])
        self.assertEqual(previous["timing"], detail["timing"])
        self.assertEqual(previous["timing"]["endAt"], "2035-12-31T16:25:00+00:00")
        self.assertEqual(previous["timing"]["durationMinutes"], 30)

    def test_delay_across_midnight_keeps_duration_and_archive_state(self):
        event = self.add_event(self.alice, "会议", source_kind="calendar", event_type="schedule",
                               occurred_at="2035-06-01T23:45:00+08:00", ended_at="2035-06-01T23:55:00+08:00")
        eid = "evt_" + event["event_id"]
        res = self.req(self.alice, "POST", "/api/v1/home/actions/execute",
                       {"actionId": "SHIFT_EVENT_TIME", "payload": {"targetEventId": eid, "shiftMinutes": 30}})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertFalse(self.read_day("2035-06-01")["timelineEvents"])
        card, = self.read_day("2035-06-02")["timelineEvents"]
        expected = {"startAt": "2035-06-02T00:15:00+08:00", "endAt": "2035-06-02T00:25:00+08:00",
                    "durationMinutes": 10, "allDay": False, "completedAt": None}
        self.assertEqual(card["timing"], expected)
        action = {"action": "complete_card", "card_id": eid}
        for _ in range(2):
            self.assertEqual(self.req(self.alice, "POST", "/v1/home/sdui/actions?live=true", action).status_code, 200)
        archive, = self.read_day("2035-06-02")["archivedSection"]["items"]
        self.assertIsNotNone(archive["timing"]["completedAt"])
        self.assertEqual(archive["timing"], dict(expected, completedAt=archive["timing"]["completedAt"]))
        self.assertEqual(self.req(self.bob, "GET", f"/api/v1/events/{eid}/detail").status_code, 404)

    def test_gap_duration_in_wire_and_native_uses_same_minutes(self):
        self.req(self.alice, "POST", "/v1/home/sdui/actions", {"action": "simulate_scenario", "scenario": "load_showcase"})
        payload = {"action": "insert_gap_spot", "card_id": "evt_morning_prep", "time": "12:15",
                   "title": "午间书店", "subtitle": "空档内停留 30 分钟"}
        for minutes in (30, 45):
            if minutes == 45:
                payload = dict(payload, duration_minutes=minutes, title="午间展览")
            res = self.req(self.alice, "POST", "/v1/home/sdui/actions", payload)
            self.assertEqual(res.status_code, 200, res.text)
            native = next(c for c in res.json()["events"] if c["title"] == payload["title"])
            self.assertEqual(native["subtitle"], f"空档内停留 {minutes} 分钟")
            self.assertEqual(native["exploreMeta"]["duration"], f"{minutes} 分钟")
            detail = self.req(self.alice, "GET", f"/api/v1/events/{native['id']}/detail").json()
            self.assertEqual(detail["timing"]["durationMinutes"], minutes)
            self.assertEqual(detail["timing"]["endAt"][11:16], "12:45" if minutes == 30 else "13:00")
            home = self.read_day(datetime.now(ZONE).date().isoformat())
            wire = next(c for c in [home["nowFocusCard"], *home["timelineEvents"]] if c and c["eventId"] == native["id"])
            self.assertEqual(wire["timing"], detail["timing"])

    def test_wire_confirm_retry_budget_and_checklist_are_consistent(self):
        self.req(self.alice, "POST", "/v1/home/sdui/actions", {"action":"simulate_scenario","scenario":"load_showcase"})
        base = "/api/v1/events/evt_travel_outbound"
        data = self.req(self.alice, "POST", base + "/recalculate", {"entityKey":"budget","newValue":700}).json()
        self.assertEqual(data["stateBindings"]["selectedPlanId"], "g14")
        body = {"actionId":"BOOK_FLIGHT_TICKET","selectedPlanId":"g14","idempotencyKey":"confirm-1"}
        result = self.req(self.alice, "POST", base + "/confirm", body).json()
        self.assertEqual(result["homeCardPatch"]["lifecycleStage"], "CONFIRMED")
        self.assertIn("HOLO_3D_PASS_CARD", [b["blockType"] for b in result["detailBlocks"]])
        self.assertEqual(self.req(self.alice, "POST", base + "/confirm", body).json(), result)
        self.assertEqual(self.req(self.alice, "POST", base + "/confirm", dict(body, selectedPlanId="mu5102")).status_code, 409)
        self.assertEqual(self.req(self.bob, "GET", base + "/detail").status_code, 404)
        self.req(self.alice, "POST", "/v1/home/sdui/actions", {"action":"confirm_card","card_id":"evt_shopping_plaza66"})
        item = "/api/v1/events/evt_shopping_plaza66/checklist/c1"
        for _ in range(2):
            patch = self.req(self.alice, "PATCH", item, {"checked":True}).json()["homeCardPatch"]
            self.assertEqual((patch["rightBadge"]["current"],patch["rightBadge"]["total"]), (1,3))

    def test_wire_day_partition_and_live_dismissal(self):
        event = self.add_event(self.alice, "今天14:00飞上海出差")
        eid = "evt_" + event["event_id"]
        url = "/api/v1/home/timeline"
        doc = self.req(self.alice, "GET", url).json()
        self.assertEqual(doc["schemaVersion"], "1.2")
        ids = [c["eventId"] for c in [doc["nowFocusCard"], *doc["timelineEvents"]] if c]
        self.assertEqual(ids, [eid])
        other = "2035-01-02"
        self.assertEqual(self.req(self.alice, "GET", url+"?date="+other).json()["dayMode"], "EMPTY_EXPLORE")
        self.req(self.alice, "POST", "/api/v1/home/day-mode", {"date":other, "mode":"REST_MODE"})
        self.assertEqual(self.req(self.alice, "GET", url+"?date="+other).json()["dayMode"], "REST_MODE")
        self.assertEqual(self.req(self.alice, "GET", url).json()["dayMode"], "ACTIVE_TIMELINE")
        dismiss = "/api/v1/home/events/"+eid+"/dismiss"
        for _ in range(2):
            self.assertEqual(self.req(self.alice, "POST", dismiss, {"reason":"USER_SWIPE_DISMISS","sourceChatId":"fixture-chat"}).status_code,200)
        feedback = self.req(self.alice,"GET","/v1/home/sdui/feedback").json()["items"]
        self.assertEqual([(x["source_event_id"], x["source_chat_id"]) for x in feedback], [(event["event_id"], "fixture-chat")])

    def test_duplicate_pending_clue_suppressed_and_travel_state_mapped(self):
        # 1. Confirm a Schedule work fed from a manual event WITH occurred_at (previously leaked duplicate card!)
        ev = self.add_event(
            self.alice,
            '{"schedule_changes":[{"id":"demo_conf","title":"项目评审会","at":"2026-12-10T16:00:00+08:00"}]}',
            source_kind="manual",
            event_type="schedule",
            occurred_at="2026-12-10T16:00:00+08:00",
        )
        unrelated = self.add_event(self.alice, "2026-12-10 19:00 和朋友吃饭", occurred_at="2026-12-10T19:00:00+08:00")
        work_id = self.req(self.alice, "POST", "/v1/agent/works", {
            "event_id": str(uuid4()), "title": "评审安排", "subagent_id": "schedule",
        }).json()["work"]["id"]
        task_id = self.req(self.alice, "POST", "/v1/agent/tasks", {
            "request_id": str(uuid4()), "work_id": work_id, "instruction": "整理评审日程",
            "events": [{"event_id": ev["event_id"], "revision": 1}],
        }).json()["task"]["id"]
        import time as _time
        task = None
        for _ in range(40):
            task = self.req(self.alice, "GET", f"/v1/agent/tasks/{task_id}").json()["task"]
            if task["status"] == "waiting_input":
                break
            _time.sleep(0.05)
        self.assertEqual(task["status"], "waiting_input")

        # Before accept: raw clue is still visible
        before_ids = {c["id"] for c in self.req(self.alice, "GET", "/v1/home/sdui").json()["events"]}
        self.assertIn("evt_" + ev["event_id"], before_ids)

        # Accept proposal -> memory_version >= 1 -> duplicate raw clue MUST disappear while confirmed card & unrelated stay
        inter = task["interaction"]
        self.assertEqual(self.req(self.alice, "POST", f"/v1/agent/tasks/{task_id}/responses", {
            "event_id": str(uuid4()), "expected_revision": task["revision"],
            "output_version": inter["output_version"], "kind": "accept_state",
            "proposal_id": inter["proposal_id"],
        }).status_code, 202)
        for _ in range(40):
            if self.req(self.alice, "GET", f"/v1/agent/works/{work_id}").json()["work"]["memory_version"] >= 1:
                break
            _time.sleep(0.05)
        after_ids = {c["id"] for c in self.req(self.alice, "GET", "/v1/home/sdui").json()["events"]}
        self.assertNotIn("evt_" + ev["event_id"], after_ids)
        self.assertIn(f"work_{work_id}_item_demo_conf", after_ids)
        self.assertIn("evt_" + unrelated["event_id"], after_ids)

        # 2. TravelAgent confirmed state (`work.state["trip"]`) maps multi-day legs, stays, activities, relay & deepLinks
        raw_trip_clue = self.add_event(self.alice, "12月1日19:40坐G7305上海虹桥去杭州东，12月3日15:20返程")
        hub = main.app.state.agent_hub
        store = hub.entries[self.alice["user"]["id"]].app.state.store
        tw_id = "work_travel_fixture"
        now_iso = datetime.now(ZONE).isoformat()
        trip_state = {
            "trip": {
                "title": "沪杭苏差旅",
                "origin_city": "上海",
                "destinations": ["杭州", "苏州"],
                "legs": [
                    {
                        "id": "leg_out", "direction": "outbound", "mode": "rail",
                        "service_no": "G7305", "carrier": "复兴号",
                        "origin_city": "上海", "destination_city": "杭州",
                        "origin_station": "上海虹桥站", "destination_station": "杭州东站",
                        "depart_at": "2035-12-01T19:40:00+08:00", "arrive_at": "2035-12-01T20:35:00+08:00",
                        "crosses_midnight": False, "seat": "05车 08F", "gate_or_platform": "14B",
                        "status": "booked", "source_refs": ["scr_trip_1:b0"],
                    },
                    {
                        "id": "leg_ret", "direction": "return", "mode": "rail",
                        "service_no": "G7061", "carrier": "复兴号",
                        "origin_city": "苏州", "destination_city": "上海",
                        "origin_station": "苏州站", "destination_station": "上海虹桥站",
                        "depart_at": "2035-12-03T15:20:00+08:00", "arrive_at": "2035-12-03T15:48:00+08:00",
                        "crosses_midnight": False, "seat": "02车 03A", "gate_or_platform": "6A",
                        "status": "planned", "source_refs": ["scr_trip_1:b0"],
                    },
                ],
                "stays": [{
                    "id": "stay_hz", "name": "杭州君悦酒店", "city": "杭州", "address": "湖滨路 28 号",
                    "check_in": "2035-12-01T21:10:00+08:00", "check_out": "2035-12-02T12:00:00+08:00",
                    "nightly_budget_yuan": 680, "late_check_in": True, "status": "booked", "source_refs": ["scr_trip_1:b0"],
                }],
                "activities": [{
                    "id": "act_wl", "kind": "scenic", "title": "西湖断桥漫步", "city": "杭州", "place": "西湖断桥",
                    "start_at": "2035-12-02T11:30:00+08:00", "end_at": "2035-12-02T13:00:00+08:00",
                    "is_outdoor": True, "notes": ["注意防雨"], "status": "confirmed", "source_refs": ["scr_trip_1:b0"],
                }],
                "disruptions": [{
                    "id": "dis_rain", "kind": "weather", "severity": "high", "affected_item_id": "act_wl",
                    "summary": "杭州中雨预警 · 推荐切换浙江美术馆",
                    "plan_b_title": "切换浙江美术馆", "plan_b_venue": "浙江美术馆",
                    "plan_b_address": "上城区南山路 138 号", "plan_b_action": "replace_indoor",
                }],
                "checklist": [{"id": "c1", "category": "id_doc", "label": "带身份证", "checked": False, "due_before_hours": 12}],
                "weather_brief": {"杭州": {"city": "杭州", "weather": "中雨", "temperature_c": 13, "is_adverse": True, "adverse_reason": "降雨预警", "source": "amap"}},
                "deep_links": [{"type": "AMAP_NAV", "target_id": "leg_out", "label": "高德导航 · 上海虹桥站", "uri": "androidamap://poi?keywords=%E4%B8%8A%E6%B5%B7%E8%99%B9%E6%A1%A5%E7%AB%99", "fallback_url": "https://uri.amap.com/search?keyword=%E4%B8%8A%E6%B5%B7%E8%99%B9%E6%A1%A5%E7%AB%99"}],
            },
            "processed_sources": ["scr_trip_1:b0"],
        }
        import json as _json
        async def _seed_travel():
            with store.transaction():
                store.db.execute(
                    "INSERT INTO works(id,owner,title,subagent_id,memory_version,state,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                    (tw_id, self.alice["user"]["id"], "沪杭苏差旅", "travel", 1, _json.dumps(trip_state, ensure_ascii=False), now_iso, now_iso),
                )
                store.db.execute(
                    "INSERT INTO mobile_evidence(event_id,revision,work_id,screen_id) VALUES(?,?,?,?)",
                    (raw_trip_clue["event_id"], 1, tw_id, "scr_trip_1"),
                )
        self.client.portal.call(_seed_travel)

        # Raw trip clue is cleanly suppressed; multi-day timeline cards & cross-day anchor appear!
        d1 = self.read_day("2035-12-01")
        d1_ids = {c["eventId"] for c in d1["timelineEvents"]}
        self.assertIn(f"work_{tw_id}_leg_leg_out", d1_ids)
        self.assertIn(f"work_{tw_id}_stay_stay_hz", d1_ids)
        self.assertNotIn("evt_" + raw_trip_clue["event_id"], {c["id"] for c in d1["nativeState"]["events"]})
        self.assertEqual(d1["multiDayAnchors"][0]["targetDate"], "2035-12-03")
        self.assertEqual(d1["multiDayAnchors"][0]["targetEventId"], f"work_{tw_id}_leg_leg_ret")

        # Day 2 outdoor activity carries activeAlert & triggers ALERTING mascot state
        d2 = self.read_day("2035-12-02")
        self.assertEqual(d2["ambientHeader"]["mascotState"], "ALERTING")
        wl_card = next(c for c in d2["timelineEvents"] if c["eventId"] == f"work_{tw_id}_act_act_wl")
        self.assertEqual(wl_card["activeAlert"]["alertType"], "WEATHER")
        self.assertEqual(wl_card["activeAlert"]["planBOptions"][0]["payload"]["venueName"], "浙江美术馆")

        # Detail view exposes normalized safe deepLinks (AMAP_NAV + CALENDAR_INSERT + RAIL_LOOKUP)
        detail = self.req(self.alice, "GET", f"/api/v1/events/work_{tw_id}_leg_leg_out/detail").json()
        link_types = {l["type"] for l in detail["deepLinks"]}
        self.assertTrue({"AMAP_NAV", "CALENDAR_INSERT", "RAIL_LOOKUP"}.issubset(link_types))
        self.assertIn("DEEP_LINK_ACTIONS", [b["blockType"] for b in detail["detailBlocks"]])

    def test_live_weather_alert_pulse_and_real_plan_b_indoor_replacement(self):
        import httpx
        from backend.home_context import HomeContext

        reported = datetime.now(ZONE).replace(microsecond=0)
        today_str = reported.date().isoformat()

        def upstream(request):
            path = request.url.path
            if path == "/v3/weather/weatherInfo":
                return httpx.Response(200, json={"status": "1", "lives": [{
                    "temperature": "13", "weather": "中雨", "reporttime": reported.strftime("%Y-%m-%d %H:%M:%S"),
                }]})
            if path in ("/v5/place/around", "/v5/place/text"):
                return httpx.Response(200, json={"status": "1", "pois": [
                    {"id": "hz_zjam", "name": "浙江美术馆", "address": "上城区南山路 138 号", "type": "科教文化服务;美术馆", "location": "120.158,30.238"},
                    {"id": "hz_book", "name": "单向空间书店", "address": "拱墅区丽水路 58 号", "type": "购物服务;书店", "location": "120.145,30.302"},
                ]})
            if path == "/v5/direction/walking":
                return httpx.Response(200, json={"status": "1", "route": {"paths": [{"distance": "540", "cost": {"duration": "420"}}]}})
            raise AssertionError("Unexpected path: " + path)

        client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        prior = main.app.state.home_context
        main.app.state.home_context = HomeContext(client, "fixture-amap-key")
        try:
            self.assertEqual(self.req(self.alice, "PUT", "/api/v1/home/context/city", {"cityCode": "330100"}).status_code, 200)
            pb_res = self.req(self.alice, "POST", "/api/v1/home/context/plan-b/refresh", {"cityCode": "330100"})
            self.assertEqual(pb_res.status_code, 200, pb_res.text)
            self.assertEqual(pb_res.json()["alternatives"][0]["name"], "浙江美术馆")
            self.assertEqual(pb_res.json()["alternatives"][0]["source"], "amap")

            outdoor = self.add_event(
                self.alice, "西湖公园徒步拍照", source_kind="calendar", event_type="schedule",
                occurred_at=f"{today_str}T14:00:00+08:00", ended_at=f"{today_str}T16:00:00+08:00",
            )
            self.add_event(
                self.alice, "湖滨晚宴聚餐", source_kind="calendar", event_type="schedule",
                occurred_at=f"{today_str}T18:30:00+08:00", ended_at=f"{today_str}T20:00:00+08:00",
            )
            outdoor_id = "evt_" + outdoor["event_id"]
            with patch.object(auraflow_contract, "home_now", return_value=datetime.fromisoformat(f"{today_str}T08:00:00+08:00")):
                tl = self.read_day(today_str)
            self.assertEqual(tl["ambientHeader"]["mascotState"], "ALERTING")
            cards = [c for c in [tl["nowFocusCard"], *tl["timelineEvents"]] if c]
            card = next(c for c in cards if c["eventId"] == outdoor_id)
            self.assertEqual(card["activeAlert"]["alertType"], "WEATHER")
            opt = card["activeAlert"]["planBOptions"][0]
            self.assertEqual(opt["kind"], "replace_indoor")
            self.assertEqual(opt["payload"]["venueName"], "浙江美术馆")

            # Execute LIVE Plan-B indoor replacement
            exec_res = self.req(self.alice, "POST", "/api/v1/home/actions/execute", {
                "actionId": opt["actionId"], "payload": opt["payload"],
            })
            self.assertEqual(exec_res.status_code, 200, exec_res.text)
            updated_cards = [c for c in [exec_res.json()["nowFocusCard"], *exec_res.json()["timelineEvents"]] if c]
            updated = next(c for c in updated_cards if c["eventId"] == outdoor_id)
            self.assertIn("浙江美术馆", updated["title"])
            self.assertIsNone(updated.get("activeAlert"))
            self.assertEqual(exec_res.json()["ambientHeader"]["mascotState"], "LISTENING")
        finally:
            self.client.portal.call(main.app.state.home_context.close)
            self.client.portal.call(client.aclose)
            main.app.state.home_context = prior

    def test_dynamic_gap_suggestion_live_amap_and_city_aware_fallback(self):
        import httpx
        from backend.home_context import HomeContext

        day = "2035-08-10"
        morning = self.add_event(
            self.alice, "晨间需求对齐", source_kind="calendar", event_type="schedule",
            occurred_at=f"{day}T09:00:00+08:00", ended_at=f"{day}T10:00:00+08:00",
        )
        self.add_event(
            self.alice, "下午方案评审", source_kind="calendar", event_type="schedule",
            occurred_at=f"{day}T15:00:00+08:00", ended_at=f"{day}T16:30:00+08:00",
        )
        morning_id = "evt_" + morning["event_id"]

        # 1. City-aware fallback when AMap is offline: Beijing gets Beijing spots, NOT Shanghai!
        self.req(self.alice, "PUT", "/api/v1/home/context/city", {"cityCode": "110000"})
        tl_bj = self.read_day(day)
        conn_bj = next(c for c in tl_bj["timelineEvents"] if c["eventId"] == morning_id)["connectorToNext"]
        self.assertEqual(conn_bj["style"], "GAP_SUGGESTION")
        self.assertTrue(len(conn_bj["suggestions"]) >= 1)
        self.assertFalse(any("西岸" in s["title"] for s in conn_bj["suggestions"]))
        self.assertTrue(any("三联" in s["title"] or "五道营" in s["title"] for s in conn_bj["suggestions"]))

        # 2. Live AMap nearby gap POI + walking ETA + LIVE adopt gap spot
        def upstream(request):
            path = request.url.path
            if path in ("/v5/place/around", "/v5/place/text"):
                return httpx.Response(200, json={"status": "1", "pois": [
                    {"id": "amap_cafe_1", "name": "湖畔手冲实验室", "address": "上城区南山路 66 号", "type": "餐饮服务;咖啡厅", "location": "120.156,30.275"},
                ]})
            if path == "/v5/direction/walking":
                return httpx.Response(200, json={"status": "1", "route": {"paths": [{"distance": "380", "cost": {"duration": "300"}}]}})
            if path == "/v3/weather/weatherInfo":
                return httpx.Response(200, json={"status": "1", "lives": [{"temperature": "22", "weather": "晴", "reporttime": "2035-08-10 08:00:00"}]})
            raise AssertionError("Unexpected path: " + path)

        client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        prior = main.app.state.home_context
        main.app.state.home_context = HomeContext(client, "fixture-amap-key")
        try:
            self.req(self.alice, "PUT", "/api/v1/home/context/city", {"cityCode": "330100"})
            g_res = self.req(self.alice, "POST", "/api/v1/home/context/gap-spots/refresh", {"cityCode": "330100"})
            self.assertEqual(g_res.status_code, 200, g_res.text)
            self.assertEqual(g_res.json()["spots"][0]["title"], "湖畔手冲实验室")
            self.assertEqual(g_res.json()["spots"][0]["source"], "amap")
            self.assertEqual(g_res.json()["spots"][0]["walkMinutes"], 5)

            tl_hz = self.read_day(day)
            conn_hz = next(c for c in tl_hz["timelineEvents"] if c["eventId"] == morning_id)["connectorToNext"]
            self.assertEqual(conn_hz["suggestions"][0]["title"], "湖畔手冲实验室")

            # Adopt live gap spot -> inserts confirmed EXPLORE card on that day!
            adopt_res = self.req(self.alice, "POST", "/api/v1/home/actions/execute", {
                "actionId": "ADOPT_GAP_SPOT",
                "payload": {"eventId": morning_id, "title": "湖畔手冲实验室", "time": conn_hz["suggestions"][0]["time"]},
            })
            self.assertEqual(adopt_res.status_code, 200, adopt_res.text)
            tl_after = self.read_day(day)
            self.assertTrue(any(c["title"] == "湖畔手冲实验室" and c["category"] == "EXPLORE" for c in tl_after["timelineEvents"]))
        finally:
            self.client.portal.call(main.app.state.home_context.close)
            self.client.portal.call(client.aclose)
            main.app.state.home_context = prior

    def test_adaptive_negative_feedback_learning_suppression_undo_and_reset(self):
        # 1. Dismiss first chitchat joke via Android alias `/api/v1/events/{id}/dismiss`
        joke1 = self.add_event(self.alice, "走，明天09:00去火星团建喝太空咖啡！")
        j1_id = "evt_" + joke1["event_id"]
        res = self.req(self.alice, "POST", f"/api/v1/events/{j1_id}/dismiss", {
            "reason": "group_chat_joke", "sourceChatId": "摸鱼闲聊群", "sender": "段子手老王",
        })
        self.assertEqual(res.status_code, 200, res.text)

        stats = self.req(self.alice, "GET", "/api/v1/home/learning-stats").json()
        self.assertEqual(stats["totalDismissed"], 1)
        self.assertGreaterEqual(stats["suppressedPatternsCount"], 1)
        self.assertTrue(any(r["kind"] == "chat" and r["pattern"] == "摸鱼闲聊群" for r in stats["rules"]))
        self.assertIn("火星团建", stats["recentFeedback"][0]["originalText"])

        # 2. Add a repeat joke clue + a real work schedule -> repeat joke actively suppressed, real meeting preserved!
        joke2 = self.add_event(self.alice, "明天10:00再去火星团建喝太空咖啡吧")
        real_meet = self.add_event(self.alice, "今天16:00项目答辩会议")
        doc = self.req(self.alice, "GET", "/v1/home/sdui").json()
        ids = {c["id"] for c in doc["events"]}
        self.assertNotIn("evt_" + joke2["event_id"], ids)
        self.assertIn("evt_" + real_meet["event_id"], ids)
        self.assertGreaterEqual(doc["stats"]["suppressedByLearningCount"], 1)

        # Bob is completely isolated from Alice's learned noise rules
        bob_stats = self.req(self.bob, "GET", "/api/v1/home/learning-stats").json()
        self.assertEqual(bob_stats["totalDismissed"], 0)

        # 3. Undo dismiss restores j1 & decrements weights
        undo_res = self.req(self.alice, "POST", f"/api/v1/events/{j1_id}/undo-dismiss")
        self.assertEqual(undo_res.status_code, 200, undo_res.text)
        stats_after_undo = self.req(self.alice, "GET", "/api/v1/home/learning-stats").json()
        self.assertEqual(stats_after_undo["totalDismissed"], 0)
        self.assertEqual(stats_after_undo["rules"], [])

        # 4. Dismiss again then reset via POST /api/v1/home/learning-stats/reset
        self.req(self.alice, "POST", f"/api/v1/events/{j1_id}/dismiss", {"reason": "USER_SWIPE_DISMISS"})
        reset_res = self.req(self.alice, "POST", "/api/v1/home/learning-stats/reset")
        self.assertEqual(reset_res.status_code, 200, reset_res.text)
        self.assertTrue(reset_res.json()["ok"])
        self.assertEqual(reset_res.json()["learningStats"]["totalDismissed"], 0)
        self.assertEqual(reset_res.json()["learningStats"]["rules"], [])

    def test_studio_demo_snapshot_and_authenticated_live_overview(self):
        # 0. /studio serves studio.html cleanly with tight CSP (and /plans stays 200!)
        studio_page = self.client.get("/studio")
        self.assertEqual(studio_page.status_code, 200)
        self.assertIn("script-src 'self'", studio_page.headers.get("content-security-policy", ""))
        self.assertEqual(self.client.get("/plans").status_code, 200)

        # 1. Read-only Judge Interactive Replay requires NO auth
        demo = self.client.get("/api/v1/studio/demo-snapshot")
        self.assertEqual(demo.status_code, 200, demo.text)
        payload = demo.json()
        self.assertEqual(payload["mode"], "interactive_replay")
        for key in ("generatedAt", "scenarioTitle", "serverTelemetry", "privacyShield", "agentTopology", "auraflow", "learningStats", "benchmark"):
            self.assertIn(key, payload)
        self.assertEqual(payload["auraflow"]["availableDates"], ["2026-12-01", "2026-12-02", "2026-12-03"])
        self.assertEqual(payload["auraflow"]["mascotState"], "ALERTING")
        self.assertEqual([s["id"] for s in payload["agentTopology"]["pipelineStages"]], ["ocr", "router", "subagent", "mcp", "state"])
        self.assertIn("models", payload["benchmark"]["metrics"])
        self.assertIn("categories", payload["benchmark"]["metrics"])
        self.assertIn("hubMetrics", payload["serverTelemetry"])
        self.assertEqual(payload["privacyShield"]["rawImagesUploaded"], 0)
        # Ensure zero competition / internal dev jargon leaks into visible Studio copy
        demo_blob = str(payload["scenarioTitle"]) + str(payload["agentTopology"]) + str(payload["benchmark"]["suite"]) + str(payload["benchmark"]["metrics"])
        for banned in ("国奖", "评委", "答辩", "脱敏线索", "端侧脱敏", "ScreenMind-Bench", "2C2G", "SDUI", "SuperAgent", "SubAgent", "可验证人机状态机", "去重省流", "负反馈", "MCP 工具网关"):
            self.assertNotIn(banned, demo_blob, f"Unexpected internal jargon in studio demo-snapshot: {banned}")

        # 2. Live overview & stream require auth
        self.assertEqual(self.client.get("/api/v1/studio/overview").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/studio/stream").status_code, 401)

        # 3. Live overview tallies real redacted PII tokens & preserves account isolation
        self.add_event(self.alice, "明天14:00去虹桥坐G7305，联系[手机号已脱敏]，证件[身份证已脱敏]，验证码[验证码已脱敏]")
        live = self.req(self.alice, "GET", "/api/v1/studio/overview").json()
        self.assertEqual(live["mode"], "live_account")
        self.assertEqual(live["privacyShield"]["rawImagesUploaded"], 0)
        self.assertEqual(live["privacyShield"]["totalPiiMasked"], 3)
        self.assertEqual(live["privacyShield"]["countsByType"]["phone"], 1)
        self.assertEqual(live["privacyShield"]["countsByType"]["id_card"], 1)
        self.assertEqual(live["privacyShield"]["countsByType"]["verification_code"], 1)
        self.assertTrue(len(live["agentTopology"]["pipelineStages"]) == 5)

        bob_live = self.req(self.bob, "GET", "/api/v1/studio/overview").json()
        self.assertEqual(bob_live["privacyShield"]["totalPiiMasked"], 0)
        self.assertEqual(bob_live["privacyShield"]["recentClues"], [])


if __name__ == "__main__":
    unittest.main()
