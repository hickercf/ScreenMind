from dataclasses import replace
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from screenmind.agents.base import tool_call
from screenmind.api import create_app
from screenmind.restaurant_search import AmapRestaurantSearch, RestaurantQuery, RestaurantSearchError
from test_engine import settings, screen, wait_task


def poi(uid, name, category="餐饮服务;中餐厅;面馆", **details):
    return {"id": uid, "name": name, "type": category, "typecode": "050100", **details}


def test_amap_uses_routes_and_budget_instead_of_straight_line_distance():
    seen = []

    def response(request):
        seen.append(request.url)
        assert request.url.host == "restapi.amap.com"
        if request.url.path.endswith("/text"):
            assert request.url.params.get("keywords") == "望京公园"
            items = [poi("park", "望京公园", "风景名胜", location="116.48,40.00")]
        elif request.url.path.endswith("/around"):
            assert request.url.params.get("location") == "116.480000,40.000000"
            assert request.url.params.get("keywords") == "面馆"
            assert request.url.params.get("show_fields") == "business"
            items = [poi("market", "附近超市", "购物服务;超市", typecode="060000"),
                     poi("m1", "清汤面馆", address="望京路 10 号", location="116.481,40", business={"cost": "52", "rating": "4.7"}),
                     poi("m2", "超时面馆", location="116.482,40", distance="50", business={"cost": "42"}),
                     poi("m3", "超预算面馆", location="116.483,40", business={"cost": "81"}),
                     poi("m4", "缺少价格面馆", location="116.484,40")]
        else:
            assert request.url.path == "/v5/direction/walking"
            assert request.url.params.get("show_fields") == "cost"
            destination = request.url.params["destination"]
            duration = {"116.481000,40.000000": "480", "116.482000,40.000000": "601"}[destination]
            return httpx.Response(200, json={"status": "1", "route": {"paths": [{"cost": {"duration": duration}}]}})
        return httpx.Response(200, json={"status": "1", "pois": items})

    service = AmapRestaurantSearch("test-key", transport=httpx.MockTransport(response))
    result, = asyncio.run(service.search(RestaurantQuery(city="北京", keyword="面馆", near="望京公园",
                                                        max_walk_minutes=10, max_cost_yuan=80)))
    assert len(seen) == 4
    assert result.model_dump() == {"id": "m1", "name": "清汤面馆", "address": "望京路 10 号",
                                  "category": "面馆", "walk_seconds": 480, "cost_yuan": 52.0, "rating": 4.7}


def test_full_street_address_uses_geocode_and_checks_precision():
    def response(request):
        if request.url.path == "/v5/place/text":
            return httpx.Response(200, json={"status": "1", "pois": []})
        if request.url.path == "/v3/geocode/geo":
            assert request.url.params["address"] == "东三环南路88号"
            return httpx.Response(200, json={"status": "1", "geocodes": [
                {"level": "道路", "location": "116.45,39.77", "formatted_address": "北京市东三环南路"},
                {"level": "门牌号", "location": "116.46,39.88", "formatted_address": "北京市朝阳区东三环南路88号"},
            ]})
        assert request.url.path == "/v5/place/around"
        assert request.url.params["location"] == "116.460000,39.880000"
        return httpx.Response(200, json={"status": "1", "pois": []})

    search = AmapRestaurantSearch("test-key", transport=httpx.MockTransport(response))
    assert asyncio.run(search.search(RestaurantQuery(city="北京", near="东三环南路88号"))) == []


def test_map_auth_failure_becomes_readable_unavailable_status():
    service = AmapRestaurantSearch("test-key", transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={"status": "0", "info": "bad test-key"})))
    with pytest.raises(RestaurantSearchError, match="暂时无法查询") as error:
        asyncio.run(service.search(RestaurantQuery(city="北京", keyword="面馆")))
    assert "test-key" not in str(error.value)


def test_dinner_screens_out_drink_shops_and_ranks_mild_cuisine_signals():
    def response(request):
        assert request.url.path == "/v5/place/text"
        if "刀削面" in request.url.params.get("keywords", ""):
            return httpx.Response(200, json={"status": "1", "pois": [
                poi("noodle", "刀削面馆", business={"keytag": "刀削面", "rating": "4.4"}),
            ]})
        return httpx.Response(200, json={"status": "1", "pois": [
            poi("cafe", "街角咖啡", "餐饮服务;咖啡厅;咖啡厅", typecode="050500", business={"rating": "4.9"}),
            poi("spicy", "重庆小吃", business={"keytag": "川菜", "rating": "4.8"}),
            poi("general", "街角小馆", business={"keytag": "河南菜", "rating": "4.7"}),
        ]})

    service = AmapRestaurantSearch("test-key", transport=httpx.MockTransport(response))
    results = asyncio.run(service.search(RestaurantQuery(city="北京", prefer_mild=True)))
    assert [(item.id, item.category) for item in results] == [("noodle", "刀削面"), ("general", "河南菜")]
    cafes_allowed = asyncio.run(service.search(RestaurantQuery(city="北京", keyword="咖啡")))
    assert cafes_allowed[0].id == "cafe"


class PartyProvider:
    mode = "openai-compatible"

    def __init__(self, city="北京"):
        self.city = city

    async def complete(self, messages, tools):
        evidence = next((json.loads(m["content"]) for m in messages if m["role"] == "tool"), None)
        if evidence is None:
            return tool_call("read_screens", {})
        if not evidence["authenticated_user_inputs"]:
            assert any(t["function"]["name"] == "search_amap_restaurants" for t in tools)
            return tool_call("search_amap_restaurants", {"city": self.city, "keyword": "面馆"})
        assert not any(t["function"]["name"] == "search_amap_restaurants" for t in tools)
        state = {"title": "周末聚餐", "time": "2026年12月5日 19:00",
                 "location": "待确认", "participants": [{"id": "a", "name": "小宁"}]}
        if not any(m["role"] == "tool" and "订位情况和实时等位仍需向门店核实" in m["content"] for m in messages):
            state["responsibilities"] = [{"title": "预订手工面馆（可订位）"}]
        return tool_call("present_party", {
            "state": state,
            "source_refs": [evidence["screens"][0]["blocks"][0]["source_ref"]],
        })

    async def close(self):
        pass


def create_task(client, chat):
    source = client.post("/api/screens", json=screen(text=chat)).json()["screen"]["id"]
    wid = client.post("/api/works", json={"event_id": "dining", "title": "周末聚餐",
                                         "subagent_id": "party"}).json()["work"]["id"]
    result = client.post("/api/tasks", json={"event_id": "search", "work_id": wid, "screen_ids": [source],
                                           "instruction": "请用高德搜索适合聚餐的餐厅，再让我选",
                                           "interaction_protocol": "cloud-v1"})
    assert result.status_code == 202, result.text
    return wid, wait_task(client, result.json()["task"]["id"])


def respond(client, task, kind, **values):
    interaction = task["interaction"]
    return client.post(f"/api/tasks/{task['id']}/responses", json={
        "event_id": f"{kind}-{task['revision']}", "expected_revision": task["revision"],
        "output_version": interaction["output_version"], "kind": kind, **values,
    })


def test_party_offers_amap_results_then_commits_only_the_user_choice(settings, monkeypatch):
    requests = []

    def search(request):
        requests.append(request)
        assert request.url.params.get("region") == "北京"
        assert request.url.params.get("keywords") == "面馆"
        assert "小宁" not in str(request.url) and "19%3A00" not in str(request.url)
        return httpx.Response(200, json={"status": "1", "pois": [
            poi("m1", "清汤面馆", address="望京路 10 号"),
            poi("m2", "手工面馆", address="望京路 12 号", business={"cost": "72"}),
        ]})

    real_init = AmapRestaurantSearch.__init__
    monkeypatch.setattr(AmapRestaurantSearch, "__init__",
                        lambda self, key: real_init(self, key, transport=httpx.MockTransport(search)))
    with TestClient(create_app(replace(settings, amap_web_key="test-key"), provider=PartyProvider())) as client:
        wid, task = create_task(client, "小宁想在北京找面馆，2026年12月5日 19:00 聚餐")
        assert task["interaction"]["kind"] == "clarification"
        assert [choice["id"] for choice in task["interaction"]["restaurant_choices"]] == ["m1", "m2"]
        assert "1. 清汤面馆" in task["interaction"]["question"]
        assert "2. 手工面馆" in task["interaction"]["question"]
        assert task["memory_proposal"] is None
        assert client.get(f"/api/works/{wid}/plan").json()["version"] == 0

        question_id = task["interaction"]["question_id"]
        assert respond(client, task, "answer", question_id=question_id, answer="3").status_code == 422
        answer = respond(client, task, "answer", question_id=question_id, answer="选第2家")
        assert answer.status_code == 202, answer.text
        selected = wait_task(client, task["id"])
        assert selected["interaction"]["kind"] == "state_proposal"
        assert selected["memory_proposal"]["plan"]["location"] == "手工面馆"
        assert selected["memory_proposal"]["restaurant"]["id"] == "m2"
        assert selected["memory_proposal"]["plan"]["responsibilities"] == []
        fields = {f["id"]: f["value"] for f in selected["interaction"]["card"]["fields"]}
        assert "参考人均 72 元" in fields["cost"] and "请向门店确认" in fields["venue_check"]
        assert client.get(f"/api/works/{wid}/plan").json()["version"] == 0

        result = respond(client, selected, "accept_state", proposal_id=selected["interaction"]["proposal_id"])
        assert result.status_code == 202, result.text
        deck = client.get(f"/api/works/{wid}/plan").json()
        assert deck["version"] == 1
        assert deck["confirmed"][0]["value"] == "手工面馆"
        assert {r["label"]: r["value"] for r in deck["confirmed"][0]["rows"]}["地点来源"] == "高德地图"
        assert len(requests) == 1


def test_restaurant_search_does_not_guess_a_city(settings, monkeypatch):
    async def unexpected(*args):
        pytest.fail("No provider request is allowed for an unsupported city guess")
    monkeypatch.setattr(AmapRestaurantSearch, "search", unexpected)
    with TestClient(create_app(replace(settings, amap_web_key="test-key"), provider=PartyProvider())) as client:
        _, task = create_task(client, "想在市图书馆附近吃面")
        assert task["interaction"]["kind"] == "clarification"
        assert "哪个城市" in task["interaction"]["question"]
        assert "restaurant_choices" not in task["interaction"]
