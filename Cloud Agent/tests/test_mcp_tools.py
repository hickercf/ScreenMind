"""Unit & integration tests for MCPToolGateway: tools, parallel batching, fallback, and security."""
import asyncio
import time

import httpx
import pytest

from screenmind.mcp_tools import MCPToolGateway
from test_engine import client, settings


def test_mcp_tool_discovery_and_offline_fallbacks():
    gw = MCPToolGateway()
    assert gw.mode == "fallback"
    tools = gw.list_tools()
    names = [t["name"] for t in tools]
    assert names == ["amap.weather", "amap.search_poi", "amap.walking_eta", "calendar.export_ics", "deeplink.build"]
    assert all("inputSchema" in t and "description" in t for t in tools)

    async def run():
        weather, w_trace = await gw.execute("amap.weather", {"city": "杭州市"})
        assert weather["city"] == "杭州" and weather["is_adverse"] is True
        assert w_trace["status"] == "fallback" and w_trace["source"] == "mock_fallback"

        pois, p_trace = await gw.execute("amap.search_poi", {"category": "indoor_backup", "city": "杭州", "limit": 2})
        assert len(pois["items"]) == 2 and p_trace["source"] == "mock_fallback"

        eta, e_trace = await gw.execute("amap.walking_eta", {
            "origin": "120.130400,30.236900", "destination": "120.135400,30.240000", "city": "杭州",
        })
        assert eta["distance_meters"] > 0 and eta["duration_minutes"] >= 1
        assert e_trace["source"] == "mock_fallback"

        ics, c_trace = await gw.execute("calendar.export_ics", {
            "calendar_name": "测试差旅",
            "events": [
                {"uid": "leg_1", "title": "上海→杭州 G7305\n防止注入",
                 "start": "2026-12-28T23:20:00+08:00", "end": "2026-12-29T00:35:00+08:00",
                 "location": "上海虹桥站"},
            ],
        })
        assert ics["event_count"] == 1
        assert "BEGIN:VEVENT" in ics["ics_content"]
        assert "SUMMARY:上海→杭州 G7305\\n防止注入" in ics["ics_content"]
        assert c_trace["status"] == "ok"

        link, d_trace = await gw.execute("deeplink.build", {
            "kind": "amap_nav", "target_id": "stay_1", "label": "导航至西湖国宾馆",
            "destination_name": "西湖国宾馆", "city": "杭州", "lng": 120.1304, "lat": 30.2369,
        })
        assert link["type"] == "AMAP_NAV" and link["uri"].startswith("androidamap://navi?")
        assert link["fallback_url"].startswith("https://uri.amap.com/")
        assert d_trace["status"] == "ok"

        rail, _ = await gw.execute("deeplink.build", {
            "kind": "rail_lookup", "label": "查询 G7305", "service_no": "G7305",
        })
        assert rail["type"] == "RAIL_LOOKUP" and "G7305" in rail["uri"]

        bad_rail, bad_trace = await gw.execute("deeplink.build", {
            "kind": "rail_lookup", "label": "恶意车次", "service_no": "javascript:alert(1)",
        })
        assert "error" in bad_rail and bad_trace["status"] == "error"

    asyncio.run(run())


def test_mcp_live_amap_transport_and_secret_hygiene():
    def handler(request):
        assert request.url.params.get("key") == "secret-amap-key"
        if request.url.path == "/v3/weather/weatherInfo":
            return httpx.Response(200, json={
                "status": "1",
                "forecasts": [{"casts": [{"date": "2026-12-29", "dayweather": "大雨", "nightweather": "中雨",
                                          "daytemp": "13", "nighttemp": "8"}]}],
            })
        if request.url.path == "/v5/direction/walking":
            return httpx.Response(200, json={
                "status": "1",
                "route": {"paths": [{"distance": "720", "cost": {"duration": "540"}}]},
            })
        return httpx.Response(200, json={
            "status": "1",
            "pois": [{"id": "p1", "name": "浙江美术馆", "address": "南山路138号",
                      "type": "科教文化服务;美术馆", "typecode": "140200", "location": "120.160,30.235",
                      "business": {"rating": "4.9"}}],
        })

    gw = MCPToolGateway("secret-amap-key", transport=httpx.MockTransport(handler))
    assert gw.mode == "live"

    async def run():
        results = await gw.execute_batch([
            {"tool": "amap.weather", "arguments": {"city": "杭州"}},
            {"tool": "amap.search_poi", "arguments": {"category": "indoor_backup", "city": "杭州", "limit": 2}},
            {"tool": "amap.walking_eta", "arguments": {"origin": "120.15,30.23", "destination": "120.16,30.24"}},
        ])
        assert results[0][0]["is_adverse"] is True and results[0][1]["source"] == "live_amap"
        assert results[1][0]["items"][0]["name"] == "浙江美术馆" and results[1][1]["source"] == "live_amap"
        assert results[2][0]["duration_seconds"] == 540 and results[2][0]["duration_minutes"] == 9
        for trace in gw.traces:
            assert "secret-amap-key" not in str(trace)

    asyncio.run(run())


def test_mcp_execute_batch_runs_in_parallel():
    gw = MCPToolGateway()

    async def slow_handler(req):
        await asyncio.sleep(0.08)
        return {"city": req.city, "ok": True}, "local", "ok"

    gw._registry["amap.weather"]["handler"] = slow_handler

    async def run():
        t0 = time.monotonic()
        batch = await gw.execute_batch([
            {"tool": "amap.weather", "arguments": {"city": "上海"}},
            {"tool": "amap.weather", "arguments": {"city": "杭州"}},
            {"tool": "amap.weather", "arguments": {"city": "苏州"}},
        ])
        elapsed = time.monotonic() - t0
        assert len(batch) == 3 and all(r[0]["ok"] for r in batch)
        # Parallel execution must take well under sequential 3 * 0.08s = 0.24s.
        assert elapsed < 0.20

    asyncio.run(run())


def test_mcp_api_endpoints(client):
    listing = client.get("/api/mcp/tools")
    assert listing.status_code == 200
    assert len(listing.json()["tools"]) == 5

    call = client.post("/api/mcp/call", json={
        "tool": "deeplink.build",
        "arguments": {"kind": "flight_lookup", "label": "MU5116 动态", "service_no": "MU5116"},
    })
    assert call.status_code == 200
    body = call.json()
    assert body["result"]["type"] == "FLIGHT_LOOKUP"
    assert "MU5116" in body["result"]["uri"]
    assert body["trace"]["status"] == "ok"
