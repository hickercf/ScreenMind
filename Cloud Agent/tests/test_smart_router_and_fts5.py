"""Tests for two-stage hybrid Router, SQLite FTS5 + Entity/Time-Slot Graph memory, and GLM failover."""
import asyncio
from dataclasses import replace
import json
import time
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from screenmind.agents import Registry
from screenmind.api import create_app
from screenmind.config import Settings
from screenmind.memory_service import MemoryService
from screenmind.providers import CompatibleProvider, ProviderError, normalize_assistant_message
from screenmind.retrieval import FTS5GraphEncoder, SQLiteHybridIndex, cjk_bigram_tokenize, extract_graph_nodes
from screenmind.router import Router
from screenmind.simplemem_adapter import RawExtractor
from screenmind.store import DomainError, Store, encode
from test_engine import client, screen, settings, upload
from test_phase_one import make_task, make_work


def uid():
    return uuid.uuid4().hex


def test_hybrid_router_classification_ambiguity_and_work_clustering(client):
    router = Router(Registry())

    # Ambiguous instruction still raises 422 cleanly.
    with pytest.raises(DomainError) as err:
        router.route({"instruction": "帮我安排聚会和答辩日程"})
    assert err.value.status == 422

    # Travel instruction triggers requires_work guidance when unbound.
    with pytest.raises(DomainError) as err:
        router.route({"instruction": "帮我整理上海到杭州的高铁出差行程"})
    assert "差旅出行" in str(err.value)

    # Create existing works and test auto work clustering via API!
    w_travel = client.post("/api/works", json={"event_id": uid(), "title": "上海杭州G7305出差", "subagent_id": "travel"}).json()["work"]
    w_party = client.post("/api/works", json={"event_id": uid(), "title": "周六小林生日聚餐", "subagent_id": "party"}).json()["work"]

    sid = upload(client, "scr-travel", "G7305 明天上海虹桥到杭州东，入住西湖酒店")
    suggest = client.post("/api/router/suggest", json={
        "instruction": "把这条车次更新到行程里",
        "screen_ids": [sid],
    })
    assert suggest.status_code == 200, suggest.text
    body = suggest.json()
    assert body["recommended_subagent_id"] == "travel"
    assert body["matched_work_id"] == w_travel["id"]
    assert body["confidence"] >= 0.5
    assert body["stage"] == "work_cluster_match"
    assert any("G7305" in s for s in body["signals"])

    # Party clustering test via screen_texts
    suggest_party = client.post("/api/router/suggest", json={
        "instruction": "算一下人均费用",
        "screen_texts": ["小林说周六生日聚餐套餐总价688元平摊"],
    }).json()
    assert suggest_party["recommended_subagent_id"] == "party"
    assert suggest_party["matched_work_id"] == w_party["id"]


def test_fts5_bigram_graph_hybrid_retrieval_isolation_and_conflict_detection(tmp_path):
    tokenized = cjk_bigram_tokenize("西湖游船 G7305 18:30")
    assert "西湖" in tokenized and "湖游" in tokenized and "g7305" in tokenized

    nodes = extract_graph_nodes("小林说 G7305 改期到 12月29日 11:30，预算 688元", speaker="小林")
    assert ("service", "G7305") in nodes["nodes"]
    assert ("person", "小林") in nodes["nodes"]
    assert nodes["polarity"] == "retraction"

    index = SQLiteHybridIndex(tmp_path / "fts5")
    try:
        # Populate one work with conflicting evidence + 15 distractors + foreign work decoy.
        index.put("alice", "w1", "scr_1:b0", {"text": "小林确定参加周五聚餐，甲场地套餐总价688元，时间 18:30", "speaker": "小林"})
        index.put("alice", "w1", "scr_2:b0", {"text": "小林临时有事退出了，甲场地时间改为 19:30，套餐总价520元", "speaker": "小林"})
        index.put("alice", "w1", "scr_3:b0", {"text": "甲场地因为只有六个座位所以没有采用"})
        for i in range(15):
            index.put("alice", "w1", f"scr_noise_{i}:b0", {"text": f"杂项提醒第{i}条：记得带纸巾和矿泉水"})
        index.put("alice", "w_other", "scr_secret:b0", {"text": "甲场地跨事项机密信息"})
        index.put("bob", "w1", "scr_bob:b0", {"text": "小林跨用户机密信息"})

        detail = index.search_detailed("alice", "w1", "为什么没有采用甲场地？小林退出后时间和价格有什么变化？", limit=6)
        assert detail["fts5_enabled"] is True
        assert "scr_3:b0" in detail["refs"][:4]
        assert "scr_1:b0" in detail["refs"] or "scr_2:b0" in detail["refs"]
        # Strict cross-work & cross-owner isolation!
        assert "scr_secret:b0" not in detail["refs"]
        assert "scr_bob:b0" not in detail["refs"]

        # Conflict detection catches status, time, and amount conflicts with provenance!
        conflict_kinds = {(c["entity"], c["kind"]) for c in detail["conflicts"]}
        assert ("小林", "status_conflict") in conflict_kinds
        assert ("甲场地", "time_conflict") in conflict_kinds
        assert ("甲场地", "amount_conflict") in conflict_kinds
        for conflict in detail["conflicts"]:
            assert set(conflict["source_refs"]).issubset({"scr_1:b0", "scr_2:b0", "scr_3:b0"})

        # Hard deletion purges FTS5 + graph edges completely.
        index.delete("alice", "w1", "scr_3:b0")
        after = index.search_detailed("alice", "w1", "六个座位", limit=5)
        assert "scr_3:b0" not in after["refs"]
    finally:
        index.close()


def test_app_boots_with_zero_bloat_fts5_memory_mode(settings, tmp_path):
    cfg = replace(settings, memory_mode="fts5", index_path=tmp_path / "fts5-idx")
    with TestClient(create_app(cfg)) as c:
        health = c.get("/api/health").json()
        assert health["memory_mode"] == "fts5"
        assert health["memory_error"] is None
        assert "travel" in health["subagents"]
        assert "amap.weather" in health["mcp_tools"]

        store = c.app.state.store
        w = c.portal.call(make_work, store)
        _, old = c.portal.call(make_task, store, w["id"], "乙场地因停电临时闭店，未采用乙场地")
        for i in range(12):
            c.portal.call(make_task, store, w["id"], f"无关聊天记录 {i}：大家早点休息")
        # Wait for background FTS5 indexing via API (runs on portal thread)
        for _ in range(100):
            if c.get(f"/api/works/{w['id']}/memory-index").json()["jobs"].get("done", 0) >= 13:
                break
            time.sleep(0.02)
        current, _ = c.portal.call(make_task, store, w["id"], "为什么没有用乙场地？")
        claimed = c.portal.call(store.claim, current["id"])
        enriched = c.portal.call(store.memory_service.enrich, claimed)
        ctx = enriched["memory_context"]
        assert ctx["mode"] == "fts5"
        assert ctx["retrieval"]["fts5_graph"] is True
        assert old["id"] in encode(ctx["history"])


def test_glm_tool_normalization_and_fallback_failover():
    # Normalize dict arguments, missing tool_call id, markdown fences, empty content, and preserve reasoning_content.
    raw = {
        "role": "assistant",
        "content": "",
        "reasoning_content": "先读取屏幕再提交",
        "tool_calls": [
            {"function": {"name": "read_screens", "arguments": {}}},
            {"id": "", "function": {"name": "present_card", "arguments": "```json\n{\"title\": \"ok\"}\n```"}},
        ],
    }
    norm = normalize_assistant_message(raw)
    assert norm["reasoning_content"] == "先读取屏幕再提交"
    assert norm["tool_calls"][0]["id"] == "call_1"
    assert norm["tool_calls"][0]["function"]["arguments"] == "{}"
    assert norm["tool_calls"][1]["id"] == "call_2"
    assert json.loads(norm["tool_calls"][1]["function"]["arguments"]) == {"title": "ok"}

    # Test Zhipu 1305 rate-limit retry + failover to fallback_model on same base URL.
    models_called = []

    def handler(request):
        body = json.loads(request.content)
        models_called.append(body["model"])
        if body["model"] == "glm-5.3-flash":
            return httpx.Response(429, json={"error": {"code": "1305", "message": "rate limit"}})
        assert body["model"] == "glm-4-flash-250414"
        return httpx.Response(200, json={
            "choices": [{"message": {
                "role": "assistant", "content": "",
                "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_screens", "arguments": "{}"}}],
            }}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        })

    async def run():
        cfg = Settings(
            provider="openai-compatible",
            base_url="https://open.bigmodel.cn/api/paas/v4",
            model="glm-5.3-flash",
            model_key="test-primary-secret",
            fallback_model="glm-4-flash-250414",
            disable_thinking=True,
        )
        provider = CompatibleProvider(cfg, httpx.MockTransport(handler))
        # Patch sleep so test runs instantaneously
        orig_sleep = asyncio.sleep
        asyncio.sleep = lambda _: orig_sleep(0)
        try:
            reply = await provider.complete([{"role": "user", "content": "hi"}], [])
            assert reply["tool_calls"][0]["function"]["name"] == "read_screens"
            assert models_called == ["glm-5.3-flash", "glm-5.3-flash", "glm-5.3-flash", "glm-4-flash-250414"]
            assert provider.last_stats["failover"] is True
            assert provider.last_stats["model"] == "glm-4-flash-250414"
        finally:
            asyncio.sleep = orig_sleep
            await provider.close()

    asyncio.run(run())


def test_screenmind_bench_50_case_mock_suite():
    import importlib.util
    from pathlib import Path
    bench_path = Path(__file__).resolve().parents[1] / "scripts/screenmind_bench.py"
    spec = importlib.util.spec_from_file_location("screenmind_bench", bench_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cases = mod.build_benchmark_cases()
    assert len(cases) == 50
    report = asyncio.run(mod.run_suite("mock"))
    sm = report["summary"]["screenmind"]
    raw = report["summary"]["raw_llm"]
    assert sm["total"] == 50
    assert sm["task_accuracy_pct"] >= 95.0
    assert sm["injection_block_pct"] == 100.0
    assert sm["task_accuracy_pct"] > raw["task_accuracy_pct"]
    assert report["process_rss_mb"] < 150.0
    md = mod.render_markdown(report)
    assert "ScreenMind SuperAgent" in md

