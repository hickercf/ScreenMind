"""Two-stage hybrid router with confidence scoring and automatic work clustering."""
from __future__ import annotations

import re
import time
import unicodedata
from typing import Any

from .store import DomainError


_SERVICE_CODE_RE = re.compile(r"\b(?:[GDCZTK]\d{1,4}|(?:MU|CA|CZ|HO|FM|HU|3U|MF|ZH|SC|9C)\d{3,4})\b", re.IGNORECASE)
_CITY_LIST = (
    "上海", "北京", "杭州", "苏州", "南京", "深圳", "广州", "成都",
    "武汉", "西安", "重庆", "厦门", "青岛", "长沙", "天津", "宁波", "无锡",
)
_ROUTE_ARROW_RE = re.compile(
    r"(" + "|".join(_CITY_LIST) + r")\s*(?:→|->|到|去|飞往|飞|前往)\s*(" + "|".join(_CITY_LIST) + r")"
)
_SPLIT_COST_RE = re.compile(r"平摊|均摊|平分|AA|人均|套餐总价|固定总价|包厢|蛋糕|聚餐|约饭", re.IGNORECASE)
_ATTENDANCE_RE = re.compile(r"参加成员|我不去了|不来了|来不了|待确认|退出")
_SCHEDULE_DEP_RE = re.compile(r"截止|deadline|ddl|须早于|答辩|提交材料|例会|组会|改期|顺延|推迟到|提前到", re.IGNORECASE)
_TRAVEL_CUE_RE = re.compile(
    r"出差|差旅|旅行|旅游|机票|航班|高铁|火车|车次|动车|登机|值机|候机|检票|跨城|返程|去程|中转|酒店入住|退房|晚到入住|行李"
)
_INFO_CUE_RE = re.compile(r"整理[^\n]{0,6}(?:通知|要点|材料|清单)|摘录|备忘|记录|汇总|总结|梳理一下|提取要点|报名通知")
_WORD_RE = re.compile(r"[a-z0-9_.:-]+|[\u3400-\u9fff]{2,}")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").strip()


def _tokens_and_bigrams(text: str) -> set[str]:
    lowered = _norm(text).casefold()
    out = set(re.findall(r"[a-z0-9_.:-]+", lowered))
    for run in re.findall(r"[\u3400-\u9fff]+", lowered):
        if len(run) == 1:
            out.add(run)
        else:
            out.update(run[i : i + 2] for i in range(len(run) - 1))
            if len(run) <= 6:
                out.add(run)
    return out


def _extract_entities(text: str) -> set[str]:
    normed = _norm(text)
    entities = {m.upper() for m in _SERVICE_CODE_RE.findall(normed)}
    for city in _CITY_LIST:
        if city in normed:
            entities.add(f"city:{city}")
    for name in re.findall(r"(?:小[林王李陈张周吴赵宁桃明]|阿[宁甲乙]|林溪|周明|陈默)", normed):
        entities.add(f"person:{name}")
    return entities


def _flatten_screens(screens: list[Any] | None) -> str:
    if not screens:
        return ""
    parts: list[str] = []
    for item in screens:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            if item.get("page_title"):
                parts.append(str(item["page_title"]))
            for block in item.get("blocks") or []:
                if isinstance(block, dict):
                    if block.get("speaker"):
                        parts.append(str(block["speaker"]))
                    if block.get("text"):
                        parts.append(str(block["text"]))
    return "\n".join(parts)


def _work_profile(work: dict[str, Any]) -> tuple[set[str], set[str]]:
    parts = [str(work.get("title") or "")]
    state = work.get("state") or {}
    if isinstance(state, dict):
        if isinstance(state.get("trip"), dict):
            trip = state["trip"]
            parts.append(str(trip.get("title") or ""))
            parts.append(str(trip.get("origin_city") or ""))
            parts.extend(str(d) for d in (trip.get("destinations") or []))
            for leg in trip.get("legs") or []:
                parts.extend(filter(None, [leg.get("service_no"), leg.get("origin_city"), leg.get("destination_city"),
                                           leg.get("origin_station"), leg.get("destination_station")]))
            for stay in trip.get("stays") or []:
                parts.extend(filter(None, [stay.get("name"), stay.get("city")]))
            for act in trip.get("activities") or []:
                parts.extend(filter(None, [act.get("title"), act.get("place"), act.get("city")]))
        if isinstance(state.get("plan"), dict):
            plan = state["plan"]
            parts.extend(filter(None, [plan.get("title"), plan.get("location"), plan.get("time")]))
            for p in plan.get("participants") or []:
                if p.get("name"):
                    parts.append(str(p["name"]))
        if isinstance(state.get("items"), dict):
            for item in state["items"].values():
                if isinstance(item, dict):
                    parts.append(str(item.get("title") or ""))
                    details = item.get("details") or {}
                    parts.extend(filter(None, [details.get("place"), details.get("service"),
                                               details.get("origin"), details.get("destination")]))
        if isinstance(state.get("card"), dict):
            parts.append(str(state["card"].get("title") or ""))
            for f in state["card"].get("fields") or []:
                parts.append(str(f.get("label") or ""))
                parts.append(str(f.get("value") or ""))
    joined = " ".join(parts)
    return _tokens_and_bigrams(joined), _extract_entities(joined)


class Router:
    """Two-stage hybrid intent router + work clusterer with strict backward compatibility."""

    def __init__(self, registry):
        self.registry = registry

    def _score_text(self, instruction: str, screen_text: str = "") -> tuple[dict[str, float], list[str], list[str]]:
        inst_low = _norm(instruction).casefold()
        combined = _norm(instruction + ("\n" + screen_text if screen_text else ""))
        combined_low = combined.casefold()
        registered = self.registry.agents
        scores: dict[str, float] = {aid: 0.0 for aid in registered}
        signals: list[str] = []

        # Stage 1: Deterministic keyword rules on instruction (preserving exact ambiguity checks).
        inst_keyword_matches: list[str] = []
        for agent in registered.values():
            hits = [k for k in agent.keywords if k.casefold() in inst_low]
            if hits:
                inst_keyword_matches.append(agent.id)
                scores[agent.id] = max(scores[agent.id], min(0.88, 0.52 + 0.12 * len(hits)))
                for h in hits[:3]:
                    signals.append(f"kw:{agent.id}:{h}")

        # Stage 2: Rich multi-signal hybrid scoring across instruction + OCR screens.
        if "travel" in scores:
            travel_score = scores["travel"]
            codes = _SERVICE_CODE_RE.findall(combined)
            if codes:
                travel_score += 0.45
                signals.extend(f"service_code:{c.upper()}" for c in dict.fromkeys(codes[:3]))
            routes = _ROUTE_ARROW_RE.findall(combined)
            if routes:
                travel_score += 0.35
                signals.extend(f"city_pair:{a}->{b}" for a, b in routes[:2])
            cues = _TRAVEL_CUE_RE.findall(combined)
            if cues:
                travel_score += min(0.40, 0.16 * len(set(cues)))
                signals.extend(f"travel_cue:{c}" for c in list(dict.fromkeys(cues))[:3])
            scores["travel"] = min(0.98, round(travel_score, 3))

        if "party" in scores:
            party_score = scores["party"]
            splits = _SPLIT_COST_RE.findall(combined)
            if splits:
                party_score += min(0.46, 0.28 + 0.12 * (len(set(splits)) - 1))
                signals.extend(f"party_cue:{s}" for s in list(dict.fromkeys(splits))[:3])
            att = _ATTENDANCE_RE.findall(combined)
            if att:
                party_score += min(0.36, 0.26 + 0.10 * (len(set(att)) - 1))
                signals.append("attendance_signal")
            scores["party"] = min(0.98, round(party_score, 3))

        if "schedule" in scores:
            sched_score = scores["schedule"]
            deps = _SCHEDULE_DEP_RE.findall(combined)
            if deps:
                sched_score += min(0.46, 0.32 + 0.12 * (len(set(deps)) - 1))
                signals.extend(f"schedule_cue:{d}" for d in list(dict.fromkeys(deps))[:3])
            scores["schedule"] = min(0.98, round(sched_score, 3))

        if "information" in scores:
            info_score = max(scores["information"], 0.24)
            if _INFO_CUE_RE.search(combined_low):
                info_score += 0.25
                signals.append("info_cue")
            scores["information"] = min(0.95, round(info_score, 3))

        # Generic support for any custom plugin registered in tests.
        for agent in registered.values():
            if agent.id not in {"information", "party", "schedule", "travel"}:
                extra_hits = [k for k in agent.keywords if k.casefold() in combined_low]
                if extra_hits:
                    scores[agent.id] = max(scores[agent.id], min(0.9, 0.55 + 0.1 * len(extra_hits)))
                    signals.append(f"plugin:{agent.id}")

        return scores, list(dict.fromkeys(signals))[:12], inst_keyword_matches

    def _match_existing_work(
        self,
        combined_text: str,
        recommended_subagent: str,
        existing_works: list[dict[str, Any]] | None,
    ) -> tuple[str | None, float, str | None]:
        if not existing_works or not combined_text.strip():
            return None, 0.0, None
        incoming_tokens = _tokens_and_bigrams(combined_text)
        incoming_entities = _extract_entities(combined_text)
        best_id, best_score, best_title = None, 0.0, None

        for work in existing_works:
            w_tokens, w_entities = _work_profile(work)
            if not w_tokens and not w_entities:
                continue
            shared_tokens = incoming_tokens & w_tokens
            shared_entities = incoming_entities & w_entities
            denom = max(1, min(len(incoming_tokens), len(w_tokens)))
            lexical_sim = len(shared_tokens) / denom
            entity_bonus = 0.0
            for ent in shared_entities:
                if not ent.startswith(("city:", "person:")):
                    entity_bonus += 0.45  # exact train/flight code match!
                else:
                    entity_bonus += 0.22
            agent_bonus = 0.12 if work.get("subagent_id") == recommended_subagent else -0.08
            score = min(1.0, lexical_sim * 0.65 + min(0.65, entity_bonus) + agent_bonus)
            qualified = bool(shared_entities) or len(shared_tokens) >= 2
            if qualified and score > best_score:
                best_id, best_score, best_title = work["id"], score, work.get("title")

        if best_score >= 0.34:
            return best_id, round(best_score, 3), best_title
        return None, 0.0, None

    def suggest_route(
        self,
        screens: list[Any],
        instruction: str = "",
        existing_works: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Recommend the best SubAgent and optionally auto-cluster into an existing work."""
        screen_text = _flatten_screens(screens)
        scores, signals, inst_matches = self._score_text(instruction, screen_text)
        ranked = sorted(scores.items(), key=lambda kv: (kv[1], kv[0] != "information"), reverse=True)
        recommended_id, top_score = ranked[0] if ranked else ("information", 0.5)
        stage = "deterministic_rules" if recommended_id in inst_matches else "hybrid_scoring"

        combined = _norm((instruction or "") + "\n" + screen_text)
        matched_work_id, work_score, work_title = self._match_existing_work(combined, recommended_id, existing_works)
        if matched_work_id:
            matched_work = next((w for w in (existing_works or []) if w["id"] == matched_work_id), None)
            if matched_work and matched_work.get("subagent_id") in self.registry.agents:
                if top_score < 0.65 or matched_work["subagent_id"] == recommended_id:
                    recommended_id = matched_work["subagent_id"]
                    top_score = max(top_score, work_score)
            stage = "work_cluster_match"
            signals.append(f"work_match:{work_title or matched_work_id}")

        agent = self.registry.agents.get(recommended_id)
        agent_name = agent.name if agent else recommended_id
        if matched_work_id:
            reason = f"识别到与已有事项「{work_title}」高度相关（相似度 {work_score:.0%}），建议归入该事项并交由「{agent_name}」处理。"
        elif signals:
            reason = f"基于特征信号（{', '.join(signals[:3])}），推荐使用「{agent_name}」（置信度 {top_score:.0%}）。"
        else:
            reason = f"未检测到特定专项指令，默认交由「{agent_name}」提取结构化卡片。"

        return {
            "recommended_subagent_id": recommended_id,
            "confidence": round(min(0.99, max(0.2, top_score)), 3),
            "matched_work_id": matched_work_id,
            "reason": reason,
            "signals": signals,
            "scores": scores,
            "stage": stage,
        }

    def decide(
        self,
        request: dict[str, Any],
        work: dict[str, Any] | None = None,
        screens: list[Any] | None = None,
        existing_works: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Full routing decision with timing, confidence, and signals; preserves route() invariants."""
        started = time.monotonic()
        selected = request.get("subagent_id")
        signals: list[str] = []
        confidence = 1.0
        stage = "deterministic_rules"
        matched_work_id = work["id"] if work else None

        if work:
            if selected and selected != work["subagent_id"]:
                raise DomainError("所选的处理方式与当前事项不符，请检查当前事项。", 422)
            selected, reason = work["subagent_id"], "work_binding"
            stage = "work_binding"
            signals.append(f"work:{work['id']}")
        elif selected:
            reason = "explicit_selection"
            stage = "explicit_selection"
            signals.append(f"explicit:{selected}")
        else:
            # Stage 1 strict instruction keyword matching (100% backward compatible with legacy tests).
            scores, signals, inst_matches = self._score_text(request["instruction"], "")
            if len(inst_matches) > 1:
                raise DomainError("这条要求涉及多种处理方式，请选择适合的事项后再开始。", 422)
            if len(inst_matches) == 1:
                selected, reason = inst_matches[0], "capability_rules"
                confidence = max(0.75, scores.get(selected, 0.75))
                stage = "deterministic_rules"
            else:
                # Stage 2 hybrid classification over instruction (and optional screens for telemetry).
                non_info = [(aid, sc) for aid, sc in scores.items() if aid != "information" and sc >= 0.45]
                if len(non_info) > 1:
                    non_info.sort(key=lambda kv: kv[1], reverse=True)
                    if non_info[0][1] - non_info[1][1] < 0.15:
                        raise DomainError("这条要求涉及多种处理方式，请选择适合的事项后再开始。", 422)
                if non_info:
                    non_info.sort(key=lambda kv: kv[1], reverse=True)
                    selected, confidence = non_info[0]
                    reason = "hybrid_scoring"
                    stage = "hybrid_scoring"
                else:
                    selected, reason = "information", "capability_rules"
                    confidence = scores.get("information", 0.5)
                    stage = "deterministic_rules"

        agent = self.registry.get(selected)
        if agent.requires_work and not work:
            raise DomainError(f"请先选择或创建一个“{agent.name}”事项，再处理这些线索。", 422)

        if not matched_work_id and existing_works:
            suggestion = self.suggest_route(screens or [], request.get("instruction", ""), existing_works)
            matched_work_id = suggestion["matched_work_id"]

        duration_ms = max(0, round((time.monotonic() - started) * 1000))
        return {
            "subagent_id": agent.id,
            "reason": reason,
            "confidence": round(confidence, 3),
            "signals": signals,
            "stage": stage,
            "matched_work_id": matched_work_id,
            "duration_ms": duration_ms,
        }

    def route(self, request, work=None):
        decision = self.decide(request, work)
        return decision["subagent_id"], decision["reason"]
