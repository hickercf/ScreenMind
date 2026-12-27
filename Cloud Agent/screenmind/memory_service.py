"""Durable indexing outside SQLite transactions; retrieval always returns original evidence."""
import asyncio
from copy import deepcopy
import json
import time

from .memory import screen_with_refs
from .retrieval import SQLiteHybridIndex, lexical_scores, terms
from .store import encode


def observed_call(component, method, *args):
    """Read thread-local usage on the calling thread, including failed model responses."""
    result, error = None, None
    try:
        result = getattr(component, method)(*args)
    except Exception as exc:
        error = exc
    return result, error, getattr(getattr(component, 'client', None), 'last_usage', {})


def enqueue(store, wid, ref):
    store.db.execute("""INSERT OR IGNORE INTO memory_jobs(owner,work_id,source_ref,status,attempts)
        VALUES(?,?,?,'pending',0)""", (store.owner, wid, ref))


def source_record(store, wid, ref):
    if ref.startswith("input:"):
        _, tid, revision = ref.split(":")
        row = store.db.execute("""SELECT i.payload FROM inputs i JOIN tasks t ON t.id=i.task_id
            WHERE t.owner=? AND t.work_id=? AND t.id=? AND i.revision=?""", (store.owner, wid, tid, int(revision))).fetchone()
        if not row:
            return None
        body = json.loads(row[0])
        if body.get("kind") != "revise":
            return None
        item = {"kind": "user_input", "source_ref": ref, "message": body.get("message", ""),
                "edits": body.get("edits", {}), "acceptance": "historical_input_not_current_instruction"}
        return {"item": item, "text": item["message"] + encode(item["edits"]), "timestamp": None, "speaker": "user"}
    sid, bid = ref.split(":", 1)
    row = store.db.execute("""SELECT s.payload,s.created_at FROM screens s JOIN work_screens ws ON ws.screen_id=s.id
        WHERE s.owner=? AND s.id=? AND ws.work_id=? AND s.deleted_at IS NULL""", (store.owner, sid, wid)).fetchone()
    if not row:
        return None
    screen = screen_with_refs({"id": sid, **json.loads(row[0])})
    block = next((b for b in screen["blocks"] if b["id"] == bid), None)
    if not block:
        return None
    screen["blocks"] = [block]
    return {"item": {"kind": "screen", "recorded_at": row[1], "acceptance": "evidence_only", "screen": screen},
            "text": block["text"], "timestamp": block.get("message_at"), "speaker": block.get("speaker")}


class MemoryService:
    def __init__(self, store, encoder, index, extractor, planner=None, mode="hybrid"):
        self.store, self.encoder, self.index, self.extractor = store, encoder, index, extractor
        self.planner, self.mode = planner, mode
        self.lock = asyncio.Lock()

    async def index_one(self):
        row = self.store.db.execute("""SELECT * FROM memory_jobs WHERE owner=? AND status IN ('pending','delete_pending')
            AND attempts<3 ORDER BY rowid LIMIT 1""", (self.store.owner,)).fetchone()
        if not row:
            return False
        wid, ref, generation = row["work_id"], row["source_ref"], row["generation"]
        delete = row["status"] == "delete_pending"
        self.store.db.execute("UPDATE memory_jobs SET status='running',attempts=attempts+1 WHERE owner=? AND work_id=? AND source_ref=?",
                              (self.store.owner, wid, ref))
        started = time.monotonic()
        try:
            record = source_record(self.store, wid, ref)
            if delete or not record:
                async with self.lock:
                    await asyncio.to_thread(self.index.delete, self.store.owner, wid, ref)
                self.store.db.execute("UPDATE memory_jobs SET status='deleted' WHERE owner=? AND work_id=? AND source_ref=?",
                                      (self.store.owner, wid, ref))
                return True
            entry, extraction_error, usage = await asyncio.to_thread(observed_call, self.extractor, 'extract', record["text"], record["timestamp"], record["speaker"])
            if usage:
                self.store.event(None, 'memory.model_usage', {'work_id': wid, 'source_ref': ref,
                    'succeeded': extraction_error is None, **usage})
            if extraction_error:
                raise extraction_error
            is_fts5 = isinstance(self.index, SQLiteHybridIndex)
            if is_fts5:
                payload = {
                    "text": entry["text"],
                    "message_at": record["timestamp"],
                    "speaker": record["speaker"],
                    "keywords": entry.get("keywords", []),
                    "persons": entry.get("persons", []),
                    "entities": entry.get("entities", []),
                }
            else:
                payload = (await asyncio.to_thread(self.encoder.encode, [entry["text"]]))[0]
            current = self.store.db.execute("SELECT generation,status FROM memory_jobs WHERE owner=? AND work_id=? AND source_ref=?",
                                            (self.store.owner, wid, ref)).fetchone()
            if current["generation"] != generation or not source_record(self.store, wid, ref):
                return True
            async with self.lock:
                await asyncio.to_thread(self.index.put, self.store.owner, wid, ref, payload)
            current = self.store.db.execute("SELECT generation FROM memory_jobs WHERE owner=? AND work_id=? AND source_ref=?",
                                            (self.store.owner, wid, ref)).fetchone()
            if current[0] != generation or not source_record(self.store, wid, ref):
                return True  # canonical whitelist already excludes stale vector; delete job will purge it
            with self.store.transaction():
                self.store.db.execute("INSERT OR REPLACE INTO memory_entries VALUES(?,?,?,?,?,?,?)",
                    (self.store.owner, wid, ref, encode(entry), self.encoder.name, self.extractor.name, generation))
                self.store.db.execute("UPDATE memory_jobs SET status='done',error=NULL WHERE owner=? AND work_id=? AND source_ref=?",
                                      (self.store.owner, wid, ref))
                self.store.event(None, "memory.indexed", {"work_id": wid, "source_ref": ref,
                    "encoder": self.encoder.name, "extractor": self.extractor.name, "elapsed_ms": round((time.monotonic()-started)*1000)})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            current = self.store.db.execute("SELECT generation FROM memory_jobs WHERE owner=? AND work_id=? AND source_ref=?",
                                            (self.store.owner, wid, ref)).fetchone()
            if current[0] == generation:
                self.store.db.execute("UPDATE memory_jobs SET status=?,error=? WHERE owner=? AND work_id=? AND source_ref=?",
                    ("delete_pending" if delete else "pending", type(exc).__name__, self.store.owner, wid, ref))
        return True

    async def run(self):
        while True:
            worked = await self.index_one()
            await asyncio.sleep(.05 if worked else .5)

    async def enrich(self, task):
        if not task["work_id"]:
            return task
        started = time.monotonic()
        base = deepcopy(task["memory_context"])
        wid = task["work_id"]
        query = (task["instruction"] + " " + " ".join(i["message"] for i in base["authenticated_user_inputs"][-3:])
                 + " " + " ".join(b["text"] for s in base["screens"] for b in s["blocks"]))[:6000]
        try:
            rows = self.store.db.execute("""SELECT e.source_ref,e.payload FROM memory_entries e JOIN memory_jobs j
                ON e.owner=j.owner AND e.work_id=j.work_id AND e.source_ref=j.source_ref
                WHERE e.owner=? AND e.work_id=? AND j.status='done' AND e.generation=j.generation
                AND e.encoder=? AND e.extractor=? ORDER BY j.rowid DESC LIMIT 2000""",
                (self.store.owner, wid, self.encoder.name, self.extractor.name)).fetchall()
            entries = {r[0]: json.loads(r[1]) for r in rows}
            plan, planning_error, planning_usage = None, None, {}
            if self.planner and entries:
                try:
                    async with asyncio.timeout(12):
                        plan, error, planning_usage = await asyncio.to_thread(observed_call, self.planner, 'plan', query)
                        if error:
                            raise error
                except Exception as exc:
                    planning_error = type(exc).__name__
                    if isinstance(exc, TimeoutError):
                        planning_usage = {'calls': 1, 'usage_reported': False}
            queries = list(dict.fromkeys([query] + (plan['queries'] if plan else [])))
            query_terms = terms(query)
            for text in queries[1:] + (plan['keywords'] + plan['entities'] if plan else []):
                query_terms.update(terms(text))
            lexical_weights = lexical_scores({r: e['text'] for r, e in entries.items()}, query_terms)
            lexical = sorted((r for r in entries if lexical_weights[r] > 0), key=lambda r: lexical_weights[r], reverse=True)[:12]
            symbolic_query = ' '.join(queries + (plan['entities'] if plan else []))
            symbolic = [r for r in entries if any(v and v in symbolic_query for k in ("keywords", "persons", "entities") for v in entries[r].get(k, []))][:12]
            degraded = planning_error is not None
            semantic, fts5_hits, graph_hits, conflicts = [], [], [], []
            is_fts5 = isinstance(self.index, SQLiteHybridIndex)
            try:
                if is_fts5:
                    for q_text in queries:
                        async with self.lock:
                            detail = await asyncio.to_thread(self.index.search_detailed, self.store.owner, wid, q_text, 12)
                        semantic.extend(r for r in detail["refs"] if r in entries and r not in semantic)
                        fts5_hits.extend(r for r in detail["fts5_hits"] if r in entries and r not in fts5_hits)
                        graph_hits.extend(r for r in detail["graph_hits"] if r in entries and r not in graph_hits)
                        for c in detail["conflicts"]:
                            live_refs = [r for r in c["source_refs"] if r in entries]
                            if len(live_refs) >= 2:
                                conflicts.append({**c, "source_refs": live_refs})
                elif self.mode != 'structured':
                    vectors = await asyncio.to_thread(self.encoder.encode, queries, True)
                    for vector in vectors:
                        async with self.lock:
                            hits = await asyncio.to_thread(self.index.search, self.store.owner, wid, vector, 12)
                        semantic.extend(r for r in hits if r in entries and r not in semantic)
            except Exception:
                semantic, degraded = [], True
            scores = {}
            for ranking in (semantic, fts5_hits, graph_hits, lexical, symbolic):
                for rank, ref in enumerate(ranking):
                    scores[ref] = scores.get(ref, 0) + 1 / (60 + rank + 1)
            # Raw supplementation for jobs that have not completed indexing, including failed jobs.
            pending = self.store.db.execute("""SELECT source_ref FROM memory_jobs WHERE owner=? AND work_id=?
                AND status NOT IN ('done','deleted','delete_pending') ORDER BY rowid DESC LIMIT 100""", (self.store.owner, wid))
            raw = []
            for row in pending:
                record = source_record(self.store, wid, row[0])
                if record and terms(record["text"]) & query_terms:
                    raw.append((len(terms(record["text"]) & query_terms), row[0]))
            chosen = [r for _, r in sorted(raw, reverse=True)[:4]] + sorted(scores, key=scores.get, reverse=True)[:plan['top_k'] if plan else 8]
            items = []
            for ref in dict.fromkeys(chosen):
                record = source_record(self.store, wid, ref)
                if record:
                    items.append(record["item"])
            items += base["history"]
            history, seen, size = [], set(), 0
            current_refs = {b["source_ref"] for s in base["screens"] for b in s["blocks"]}
            current_refs.update(i["source_ref"] for i in base["authenticated_user_inputs"])
            for item in items:
                item = deepcopy(item)
                if item["kind"] == "screen":
                    item["screen"]["blocks"] = [b for b in item["screen"]["blocks"] if b["source_ref"] not in seen | current_refs]
                    refs = {b["source_ref"] for b in item["screen"]["blocks"]}
                else:
                    refs = {item["source_ref"]} - seen - current_refs
                if not refs:
                    continue
                cost = len(json.dumps(item, ensure_ascii=False))
                if size + cost > base["history_char_budget"]:
                    base["history_omitted"] = True
                    continue
                seen.update(refs)
                history.append(item)
                size += cost
            # Deduplicate conflicts by (entity, kind)
            unique_conflicts = []
            seen_c = set()
            for c in conflicts:
                key = (c["entity"], c["kind"])
                if key not in seen_c:
                    seen_c.add(key)
                    unique_conflicts.append(c)
            base.update(
                mode=self.mode + ('-degraded' if degraded else ''),
                history=history,
                history_chars_used=size,
                conflicts=unique_conflicts[:8],
                retrieval={
                    "encoder": self.encoder.name,
                    "extractor": self.extractor.name,
                    "indexed_candidates": len(entries),
                    "unindexed_candidates": len(raw),
                    "semantic_vectors": (not is_fts5) and self.mode != 'structured',
                    "fts5_graph": is_fts5,
                    "fts5_hits": fts5_hits[:12],
                    "graph_hits": graph_hits[:12],
                    "conflicts_detected": len(unique_conflicts),
                    "plan": plan,
                    "planning_error": planning_error,
                    "planning_usage": planning_usage,
                    "selected_source_refs": list(dict.fromkeys(chosen)),
                    "elapsed_ms": round((time.monotonic() - started) * 1000),
                },
            )
            # No await between validity check and storing the assembled snapshot.
            if self.store.current(task["id"], task["revision"]) and self.store.sources_live(task):
                self.store.db.execute("UPDATE tasks SET memory_context=? WHERE id=?", (encode(base), task["id"]))
                self.store.event(task['id'], 'memory.retrieved', base['retrieval'])
                task = {**task, "memory_context": base}
        except Exception as exc:
            self.store.event(task["id"], "memory.fallback", {"revision": task["revision"], "reason": type(exc).__name__})
        return task
