"""Replay the gateway checks with isolated storage and deterministic model responses."""
from pathlib import Path
import json
import time
from unittest.mock import patch
from uuid import uuid4

import httpx

from screenmind.agents.base import tool_call
from screenmind.api import create_app
from screenmind.restaurant_search import AmapRestaurantSearch

FIXTURES = Path(__file__).with_name("fixtures")
TRIP_DATES = ("2026-12-01", "2026-12-02", "2026-12-03")
PARTY_DATE = "2026-12-05"
MEAL_LOCATION = "北京，集合点是首都图书馆。步行10分钟以内，人均80元以内，想吃不辣的。"
MEAL_TIME = "选2026年12月5日19:00，请先给我最终安排。"


class Replay:
    def __init__(self, session):
        self.call = session.call

    def get(self, path):
        return self.call("GET", path)[1]

    def post(self, path, **body):
        return self.call("POST", path, body)[1]

    def event(self, text, stamp, source="screenshot_ocr", kind="message", message_at=None):
        event_id = str(uuid4())
        payload = {"text": text}
        if message_at:
            payload["screen"] = {
                "event_id": event_id, "session_id": "travel-acceptance", "app_package": "cn.screenmind.qachat",
                "app_name": "旅行验收", "page_title": "聊天", "captured_at": stamp,
                "blocks": [{"id": "message", "kind": "chat", "text": text, "message_at": message_at}],
            }
        return self.post("/v1/events", event_id=event_id, revision=1,
                         source_kind=source, event_type=kind, captured_at=stamp,
                         review_status="confirmed", timezone="Asia/Shanghai",
                         payload=payload)

    def work(self, plugin, title):
        return self.post("/v1/agent/works", event_id=str(uuid4()), title=title,
                         subagent_id=plugin)["work"]["id"]

    def start(self, work, event, instruction):
        return self.wait(self.post("/v1/agent/tasks", request_id=str(uuid4()), work_id=work,
                                   instruction=instruction, events=[{"event_id": event["event_id"],
                                                                     "revision": event["revision"]}])["task"]["id"])

    def wait(self, task_id):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            task = self.get(f"/v1/agent/tasks/{task_id}")["task"]
            if task["status"] not in ("queued", "running"):
                assert task["status"] == "waiting_input", task.get("error") or task["status"]
                return task
            time.sleep(.08)
        raise AssertionError("等待云端处理超时。")

    def answer(self, task, value):
        self.respond(task, "answer", question_id=task["interaction"]["question_id"], answer=value)
        return self.wait(task["id"])

    def respond(self, task, kind, **fields):
        return self.post(f"/v1/agent/tasks/{task['id']}/responses",
                         event_id=str(uuid4()), expected_revision=task["revision"],
                         output_version=task["interaction"]["output_version"], kind=kind, **fields)

    def accept(self, task):
        assert task["interaction"]["kind"] == "state_proposal", "当前任务没有待确认方案。"
        self.respond(task, "accept_state", proposal_id=task["interaction"]["proposal_id"])

    def deck(self, work):
        return self.get(f"/v1/agent/works/{work}/plan")

    def home(self, day):
        return self.get(f"/api/v1/home/timeline?date={day}&clientCapabilities=ANDROID_COMPAT")

    def confirmed(self, work, days):
        result = {}
        for day in days:
            home = self.home(day)
            visible = {item["eventId"] for item in [home["nowFocusCard"], *home["timelineEvents"]] if item}
            result.update({item["id"]: item for item in home["nativeState"]["events"]
                           if item["id"] in visible and item.get("sourceWorkId") == work
                           and item["lifecycleStage"] == "CONFIRMED"})
        return result

    def source_cards(self, day):
        native = self.home(day)["nativeState"]
        return {card["sourceEventId"] for card in [*native["events"], native["crossDayRelay"]]
                if card and card.get("sourceEventId")}


class PartyFixtureProvider:
    mode = "openai-compatible"

    async def complete(self, messages, tools):
        evidence = next((json.loads(m["content"]) for m in messages if m.get("name") == "read_screens"), None)
        if evidence is None:
            return tool_call("read_screens", {})
        ref = evidence["screens"][0]["blocks"][0]["source_ref"]
        answers = [entry["message"] for entry in evidence["authenticated_user_inputs"]]
        if not answers:
            return tool_call("ask_clarification", {"question": "请告诉我城市和集合点。", "source_refs": [ref]})
        if len(answers) == 1:
            return tool_call("search_amap_restaurants", {"city": "北京", "near": "首都图书馆",
                             "max_walk_minutes": 10, "max_cost_yuan": 80, "prefer_mild": True})
        if len(answers) == 2:
            return tool_call("ask_clarification", {"question": "你们选12月5日19:00还是12月6日12:00？",
                                                   "source_refs": [ref]})
        return tool_call("present_party", {
            "state": {"title": "周末聚餐", "time": "2026年12月5日 19:00", "location": "待确认",
                      "participants": [{"id": "tao", "name": "小桃"}, {"id": "ning", "name": "阿宁"}]},
            "source_refs": [ref],
        })

    async def close(self):
        pass


def amap_fixture(request):
    restaurants = [
        ("青禾面馆", 55, "清汤面", 360),
        ("南巷小馆", 72, "家常菜", 540),
        ("桥边粤菜馆", 79, "粤菜", 600),
        ("超预算餐厅", 88, "家常菜", 480),
        ("步行超时面馆", 48, "清汤面", 601),
    ]
    path = request.url.path
    params = request.url.params
    assert request.url.host == "restapi.amap.com" and params["key"] == "local-qa"
    if path == "/v5/place/text":
        assert params["keywords"] == "首都图书馆" and params["region"].removesuffix("市") == "北京"
        data = {"pois": [{"name": "首都图书馆", "location": "116.46,39.88"}]}
    elif path == "/v5/place/around":
        assert params["location"] == "116.460000,39.880000" and params["types"] == "050000"
        data = {"pois": [
            {"id": f"qa{index}", "name": name, "address": f"测试路{index}号",
             "type": f"餐饮服务;中餐厅;{category}", "typecode": "050100",
             "location": f"116.47{index},39.88", "business": {"cost": str(cost)}}
            for index, (name, cost, category, _) in enumerate(restaurants, 1)
        ]}
    else:
        assert path == "/v5/direction/walking" and params["origin"] == "116.460000,39.880000"
        seconds = {f"116.47{index}000,39.880000": row[3] for index, row in enumerate(restaurants, 1)}
        data = {"route": {"paths": [{"cost": {"duration": str(seconds[params["destination"]])}}]}}
    return httpx.Response(200, json={"status": "1", **data})


def location(session, passed):
    with session() as client:
        api = Replay(client)
        date = "2026-11-29"
        before = api.home(date)["nativeState"]["events"]
        sample = api.event("大致位置（纬度 39.875，经度 116.466）", date + "T12:00:00+08:00",
                           "location", "location")
        assert any(item["event_id"] == sample["event_id"] and item["source_kind"] == "location"
                   for item in api.get("/v1/events")["items"]), "同步后找不到这条位置线索。"
        passed("网关保留了已同步的大致位置线索。")
        assert api.home(date)["nativeState"]["events"] == before, "位置线索意外生成首页卡片。"
        passed("首页未因单次位置记录新增日程。")


def party(session, passed):
    search = AmapRestaurantSearch("local-qa", transport=httpx.MockTransport(amap_fixture))
    with (patch("backend.agent_bridge.create_app",
                side_effect=lambda settings: create_app(settings, provider=PartyFixtureProvider())),
          patch("screenmind.worker.AmapRestaurantSearch", return_value=search),
          session(SCREENMIND_AMAP_WEB_KEY="local-qa") as client):
        api = Replay(client)
        text = (FIXTURES / "party-ocr.txt").read_text(encoding="utf-8")
        event = api.event(text, "2026-11-28T20:10:00+08:00")
        work = api.work("party", "周末聚餐")
        task = api.start(work, event, "按聊天条件找餐厅，选店和时间后再确认。")
        output = task["interaction"]
        assert output["kind"] == "clarification" and "城市" in output["question"], "缺少城市追问。"
        passed("读取同一张聊天原图的 OCR 文本后，先追问城市。")
        task = api.answer(task, MEAL_LOCATION)
        choices = task["interaction"]["restaurant_choices"]
        assert [(item["name"], item["walk_seconds"], item["cost_yuan"]) for item in choices] == [
            ("青禾面馆", 360, 55.0), ("南巷小馆", 540, 72.0), ("桥边粤菜馆", 600, 79.0)
        ], "候选未通过步行或预算筛选。"
        assert all(c["name"] in task["interaction"]["question"] for c in choices), "备选缺少展示文案。"
        passed("高德模拟响应经过真实筛选，保留三家步行至多 10 分钟、人均至多 80 元的门店。")
        task = api.answer(task, "选第2家")
        output = task["interaction"]
        assert output["kind"] == "clarification" and all(t in output["question"] for t in ("19:00", "12:00")), "选店后未追问时间。"
        passed("选第二家后，仍需在两个时间中做选择。")
        task = api.answer(task, MEAL_TIME)
        assert task["interaction"]["kind"] == "state_proposal" and api.deck(work)["version"] == 0
        assert not api.confirmed(work, (PARTY_DATE,)), "用户确认前出现正式首页安排。"
        assert task["memory_proposal"]["restaurant"]["id"] == choices[1]["id"], "草稿使用了其他门店。"
        passed("所选门店进入候选，正式方案等待用户确认。")
        api.accept(task)
        cards = list(api.confirmed(work, (PARTY_DATE,)).values())
        assert len(cards) == 1 and cards[0]["subtitle"] == choices[1]["name"] and cards[0]["time"] == "19:00"
        assert api.deck(work)["version"] == 1, "确认后版本未更新。"
        assert event["event_id"] not in api.source_cards(PARTY_DATE), "确认后原聊天仍有一张首页卡。"
        assert any(item["event_id"] == event["event_id"] for item in api.get("/v1/events")["items"])
        passed("首页显示所选门店和时段，原聊天留在线索页。")


def travel(session, passed):
    items = json.loads((FIXTURES / "travel-schedule.json").read_text(encoding="utf-8"))
    with session() as client:
        api = Replay(client)
        work = api.work("schedule", "沪杭苏三日游")
        original = api.event(json.dumps({"schedule_changes": items}, ensure_ascii=False),
                             "2026-11-29T08:27:00+08:00", message_at="2026-11-29T08:26:00+08:00")
        first = api.start(work, original, "整理已谈妥的三日旅行日程。")
        assert api.deck(work)["version"] == 0 and not api.confirmed(work, TRIP_DATES), "首轮确认前已生成正式日程。"
        api.accept(first)
        before = api.confirmed(work, TRIP_DATES)
        expected = {(item["title"], item["at"]) for item in items}
        assert {(card["title"], card["scheduledAt"]) for card in before.values()} == expected, "首轮首页卡片未保留全部日期、地点和时间。"
        for date in TRIP_DATES:
            day_cards = api.confirmed(work, (date,)).values()
            assert {(card["title"], card["scheduledAt"]) for card in day_cards} == {
                row for row in expected if row[1].startswith(date)
            }, f"{date} 首页归日错误。"
        passed("三天六项行程按当地日期落位，12 月 2 日夜间出发与 12 月 3 日凌晨抵达分属两天。")
        update = api.event(json.dumps({"schedule_changes": [{"id": "west-lake", "at": "2026-12-02T11:30:00+08:00"}]}),
                           "2026-11-29T09:06:00+08:00", message_at="2026-11-29T09:01:00+08:00")
        second = api.start(work, update, "采用西湖新时间，等我确认。")
        assert api.deck(work)["version"] == 1 and api.confirmed(work, TRIP_DATES) == before, "改期候选提前覆盖原安排。"
        passed("改期候选仍待确认，原首页日程保留。")
        api.accept(second)
        after = api.confirmed(work, TRIP_DATES)
        assert api.deck(work)["version"] == 2 and before.keys() == after.keys(), "改期后日期卡片丢失或重复。"
        rescheduled = f"work_{work}_item_west-lake"
        assert {key: card["scheduledAt"] for key, card in after.items()} == {
            key: ("2026-12-02T11:30:00+08:00" if key == rescheduled else card["scheduledAt"])
            for key, card in before.items()
        }, "改期影响了其他日程。"
        sources = {original["event_id"], update["event_id"]}
        assert not sources & api.source_cards(TRIP_DATES[0]), "旅行聊天在首页重复生成了卡片。"
        assert sources <= {item["event_id"] for item in api.get("/v1/events")["items"]}
        passed("西湖集合以同一卡片从 10:30 改到 11:30，其余五项保留。")
        passed("两轮聊天留在线索页，确认后首页没有重复的来源卡。")


CASES = {"location": location, "party": party, "travel": travel}
