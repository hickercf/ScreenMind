"""Replaceable encoders, LanceDB adapter, and 2GB-friendly SQLite FTS5 + Entity/Time-Slot Graph retrieval."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any
import unicodedata


_ALNUM_RE = re.compile(r"[a-z0-9_.:-]+")
_CJK_RE = re.compile(r"[\u3400-\u9fff]+")
_SERVICE_RE = re.compile(r"\b(?:[GDCZTK]\d{1,4}|(?:MU|CA|CZ|HO|FM|HU|3U|MF|ZH|SC|9C)\d{3,4})\b", re.IGNORECASE)
_CITY_LIST = (
    "上海", "北京", "杭州", "苏州", "南京", "深圳", "广州", "成都",
    "武汉", "西安", "重庆", "厦门", "青岛", "长沙", "天津", "宁波", "无锡",
)
_VENUE_RE = re.compile(
    r"(?:[甲乙丙丁]场地|[\u4e00-\u9fff]{2,8}(?:酒店|宾馆|餐厅|饭店|面馆|小馆|咖啡|美术馆|博物馆|公园|广场|机场|高铁站|火车站|东站|南站|虹桥|码头|书店|中心))"
)
_PERSON_RE = re.compile(r"(?:小[林王李陈张周吴赵宁桃明]|阿[宁甲乙]|林溪|周明|陈默)")
_TIME_SLOT_RE = re.compile(r"(?:20\d{2}[-年/]\d{1,2}[-月/]\d{1,2}日?|\d{1,2}月\d{1,2}日|(?:本|这|下)?周[一二三四五六日天]|\b\d{1,2}:\d{2}\b)")
_AMOUNT_RE = re.compile(r"(?:[¥￥]\s*\d+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?\s*元)")
_RETRACTION_RE = re.compile(r"不去了|不来了|退出|取消|改期|延期|推迟|延误|晚点|闭店|停航|换到|改签|未采用|没有采用|没有选择|未选择|不用转|先别转")
_TENTATIVE_RE = re.compile(r"可能|待定|待确认|不一定|看情况|暂定")
_CONFIRM_RE = re.compile(r"已出票|已完成|已确认|确定参加|已订|定在|安排在|参加成员")
_CHANGE_QUERY_RE = re.compile(r"为什么|改期|变更|退出|取消|延误|冲突|重新|核实|变化|对比|之前|原因")


def terms(text):
    text = text.casefold()
    tokens = _ALNUM_RE.findall(text)
    for run in _CJK_RE.findall(text):
        tokens.extend(run)
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return set(tokens)


def cjk_bigram_tokenize(text: str) -> str:
    """Produce space-separated alphanumeric + CJK unigram/bigram tokens for SQLite FTS5."""
    normed = unicodedata.normalize("NFKC", text or "").casefold()
    tokens: list[str] = []
    tokens.extend(_ALNUM_RE.findall(normed))
    for run in _CJK_RE.findall(normed):
        tokens.extend(list(run))
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return " ".join(tokens)


def _fts5_match_query(query: str, max_terms: int = 24) -> str:
    """Build a safe FTS5 OR query from CJK bigrams & alnum terms (immune to FTS5 syntax injection)."""
    normed = unicodedata.normalize("NFKC", query or "").casefold()
    picked: list[str] = []
    # Prioritize alnum codes and CJK bigrams first, then unigrams.
    for tok in _ALNUM_RE.findall(normed):
        clean_tok = tok.replace('"', "")
        if clean_tok and clean_tok not in picked:
            picked.append(clean_tok)
    for run in _CJK_RE.findall(normed):
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in picked:
                picked.append(bg)
    if len(picked) < max_terms:
        for run in _CJK_RE.findall(normed):
            for ch in run:
                if ch not in picked:
                    picked.append(ch)
                    if len(picked) >= max_terms:
                        break
    return " OR ".join(f'"{tok}"' for tok in picked[:max_terms])


def extract_graph_nodes(text: str, timestamp: str | None = None, speaker: str | None = None) -> dict[str, Any]:
    """Deterministic sub-millisecond entity, time-slot, amount, and polarity extractor (<1MB RAM)."""
    normed = unicodedata.normalize("NFKC", text or "")
    nodes: list[tuple[str, str]] = []
    for svc in dict.fromkeys(m.upper() for m in _SERVICE_RE.findall(normed)):
        nodes.append(("service", svc))
    for city in _CITY_LIST:
        if city in normed:
            nodes.append(("city", city))
    for venue in dict.fromkeys(_VENUE_RE.findall(normed)):
        nodes.append(("venue", venue))
    persons = list(dict.fromkeys(_PERSON_RE.findall(normed)))
    if speaker and speaker not in {"user", "Unknown"} and len(speaker) <= 30 and speaker not in persons:
        persons.insert(0, speaker)
    for person in persons:
        nodes.append(("person", person))
    time_slots = list(dict.fromkeys(_TIME_SLOT_RE.findall(normed)))
    for slot in time_slots:
        nodes.append(("time_slot", slot))
    amounts = list(dict.fromkeys(a.replace(" ", "") for a in _AMOUNT_RE.findall(normed)))
    for amt in amounts:
        nodes.append(("amount", amt))

    if _RETRACTION_RE.search(normed):
        polarity = "retraction"
    elif _TENTATIVE_RE.search(normed):
        polarity = "tentative"
    elif _CONFIRM_RE.search(normed):
        polarity = "confirmation"
    else:
        polarity = "neutral"

    return {
        "nodes": list(dict.fromkeys(nodes))[:40],
        "time_slots": time_slots[:8],
        "amounts": amounts[:6],
        "polarity": polarity,
        "timestamp": timestamp,
        "entities": [v for _, v in nodes[:24]],
        "persons": persons[:12],
    }


def lexical_scores(documents, query_terms):
    """BM25-style binary term frequency with length normalization and corpus IDF."""
    tokens = {ref: terms(text) for ref, text in documents.items()}
    count = len(tokens)
    average = sum(map(len, tokens.values())) / max(count, 1) or 1
    frequencies = {term: sum(term in values for values in tokens.values()) for term in query_terms}
    scores = {}
    for ref, values in tokens.items():
        length_factor = 1 + 1.2 * (.25 + .75 * len(values) / average)
        scores[ref] = sum(math.log(1 + (count - frequencies[t] + .5) / (frequencies[t] + .5)) * 2.2 / length_factor
                          for t in values & query_terms)
    return scores


class FTS5GraphEncoder:
    """Zero-ML lightweight encoder marker for SQLite FTS5 + Entity/Time-Slot Graph mode."""
    name = "sqlite-fts5-graph-v1"
    dimension = 0

    def encode(self, texts, query=False):
        return [str(t) for t in texts]


class SQLiteHybridIndex:
    """2GB-friendly SQLite FTS5 BM25 + CJK bigram + Entity/Time-Slot Graph hybrid index (<50MB RAM)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if self.path.suffix != ".sqlite3":
            self.path.mkdir(parents=True, exist_ok=True)
            self.db_file = self.path / "hybrid_fts5.sqlite3"
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db_file = self.path
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.db_file, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self._fts5_enabled = self._init_schema()

    def _init_schema(self) -> bool:
        with self._lock:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS memory_docs (
                    owner TEXT NOT NULL,
                    work_id TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    tokenized TEXT NOT NULL,
                    entity_tokens TEXT NOT NULL,
                    polarity TEXT NOT NULL DEFAULT 'neutral',
                    event_time TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(owner, work_id, source_ref)
                );
                CREATE TABLE IF NOT EXISTS memory_graph_edges (
                    owner TEXT NOT NULL,
                    work_id TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    node_type TEXT NOT NULL,
                    node_value TEXT NOT NULL,
                    polarity TEXT NOT NULL DEFAULT 'neutral',
                    time_slot TEXT,
                    amount TEXT,
                    snippet TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(owner, work_id, source_ref, node_type, node_value)
                );
                CREATE INDEX IF NOT EXISTS idx_graph_lookup
                    ON memory_graph_edges(owner, work_id, node_type, node_value);
                CREATE INDEX IF NOT EXISTS idx_graph_ref
                    ON memory_graph_edges(owner, work_id, source_ref);
            """)
            try:
                self.db.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                        owner UNINDEXED,
                        work_id UNINDEXED,
                        source_ref UNINDEXED,
                        tokenized,
                        entity_tokens
                    )
                """)
                return True
            except sqlite3.OperationalError:
                return False

    def close(self):
        with self._lock:
            self.db.close()

    def put(self, owner: str, work_id: str, ref: str, payload: Any, *, timestamp: str | None = None, speaker: str | None = None):
        if isinstance(payload, dict):
            text = str(payload.get("text") or "")
            timestamp = timestamp or payload.get("message_at") or payload.get("timestamp")
            speaker = speaker or payload.get("speaker")
            extra_entities = [str(e) for k in ("keywords", "persons", "entities") for e in payload.get(k, []) if e]
        else:
            text = str(payload or "")
            extra_entities = []

        tokenized = cjk_bigram_tokenize(text)
        graph = extract_graph_nodes(text, timestamp=timestamp, speaker=speaker)
        all_entities = list(dict.fromkeys([*graph["entities"], *extra_entities]))
        entity_tokens = cjk_bigram_tokenize(" ".join(all_entities))
        stamp = datetime.now(timezone.utc).isoformat()
        primary_slot = graph["time_slots"][0] if graph["time_slots"] else None
        primary_amount = graph["amounts"][0] if graph["amounts"] else None
        snippet = text.strip().replace("\n", " ")[:140]

        with self._lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute(
                    "DELETE FROM memory_graph_edges WHERE owner=? AND work_id=? AND source_ref=?",
                    (owner, work_id, ref),
                )
                if self._fts5_enabled:
                    self.db.execute(
                        "DELETE FROM memory_fts WHERE owner=? AND work_id=? AND source_ref=?",
                        (owner, work_id, ref),
                    )
                    self.db.execute(
                        "INSERT INTO memory_fts(owner, work_id, source_ref, tokenized, entity_tokens) VALUES(?,?,?,?,?)",
                        (owner, work_id, ref, tokenized, entity_tokens),
                    )
                self.db.execute(
                    """INSERT OR REPLACE INTO memory_docs
                       (owner, work_id, source_ref, raw_text, tokenized, entity_tokens, polarity, event_time, updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (owner, work_id, ref, text[:12000], tokenized, entity_tokens, graph["polarity"], timestamp, stamp),
                )
                for node_type, node_value in graph["nodes"]:
                    self.db.execute(
                        """INSERT OR REPLACE INTO memory_graph_edges
                           (owner, work_id, source_ref, node_type, node_value, polarity, time_slot, amount, snippet)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (owner, work_id, ref, node_type, node_value, graph["polarity"], primary_slot, primary_amount, snippet),
                    )
                for ent in extra_entities[:16]:
                    self.db.execute(
                        """INSERT OR IGNORE INTO memory_graph_edges
                           (owner, work_id, source_ref, node_type, node_value, polarity, time_slot, amount, snippet)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (owner, work_id, ref, "entity", ent, graph["polarity"], primary_slot, primary_amount, snippet),
                    )
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def delete(self, owner: str, work_id: str, ref: str):
        with self._lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute("DELETE FROM memory_docs WHERE owner=? AND work_id=? AND source_ref=?", (owner, work_id, ref))
                self.db.execute("DELETE FROM memory_graph_edges WHERE owner=? AND work_id=? AND source_ref=?", (owner, work_id, ref))
                if self._fts5_enabled:
                    self.db.execute("DELETE FROM memory_fts WHERE owner=? AND work_id=? AND source_ref=?", (owner, work_id, ref))
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def search_detailed(self, owner: str, work_id: str, query: str, limit: int = 12) -> dict[str, Any]:
        query_text = str(query or "")
        fts_ranking: list[str] = []
        graph_ranking: list[str] = []
        polarity_ranking: list[str] = []

        with self._lock:
            # 1. SQLite FTS5 BM25 over CJK bigrams + entity tokens.
            match_expr = _fts5_match_query(query_text)
            if self._fts5_enabled and match_expr:
                try:
                    rows = self.db.execute(
                        """SELECT source_ref, bm25(memory_fts, 1.0, 2.0) AS score
                           FROM memory_fts
                           WHERE owner=? AND work_id=? AND memory_fts MATCH ?
                           ORDER BY score ASC LIMIT ?""",
                        (owner, work_id, match_expr, limit),
                    ).fetchall()
                    fts_ranking = [r["source_ref"] for r in rows]
                except sqlite3.OperationalError:
                    fts_ranking = []
            if not fts_ranking:
                docs = {
                    r["source_ref"]: r["raw_text"]
                    for r in self.db.execute(
                        "SELECT source_ref, raw_text FROM memory_docs WHERE owner=? AND work_id=? LIMIT 2000",
                        (owner, work_id),
                    ).fetchall()
                }
                q_terms = terms(query_text)
                if docs and q_terms:
                    l_scores = lexical_scores(docs, q_terms)
                    fts_ranking = sorted((r for r in docs if l_scores[r] > 0), key=l_scores.get, reverse=True)[:limit]

            # 2. Entity & Time-Slot Graph 1-hop + 2-hop expansion.
            q_graph = extract_graph_nodes(query_text)
            graph_scores: dict[str, float] = defaultdict(float)
            seed_refs: set[str] = set()
            for node_type, node_value in q_graph["nodes"]:
                rows = self.db.execute(
                    """SELECT source_ref, polarity FROM memory_graph_edges
                       WHERE owner=? AND work_id=? AND node_type=? AND node_value=?""",
                    (owner, work_id, node_type, node_value),
                ).fetchall()
                weight = 2.0 if node_type in {"service", "venue", "person"} else 1.2
                for row in rows:
                    ref = row["source_ref"]
                    graph_scores[ref] += weight
                    seed_refs.add(ref)
            # 2-hop expansion through shared venues/services/persons from 1-hop seeds.
            if seed_refs:
                placeholders = ",".join("?" for _ in seed_refs)
                neighbor_nodes = self.db.execute(
                    f"""SELECT DISTINCT node_type, node_value FROM memory_graph_edges
                        WHERE owner=? AND work_id=? AND source_ref IN ({placeholders})
                          AND node_type IN ('service','venue','person')""",
                    (owner, work_id, *seed_refs),
                ).fetchall()
                for n_type, n_val in neighbor_nodes[:12]:
                    rows = self.db.execute(
                        """SELECT source_ref FROM memory_graph_edges
                           WHERE owner=? AND work_id=? AND node_type=? AND node_value=?""",
                        (owner, work_id, n_type, n_val),
                    ).fetchall()
                    for row in rows:
                        if row["source_ref"] not in seed_refs:
                            graph_scores[row["source_ref"]] += 0.65
            graph_ranking = sorted(graph_scores, key=graph_scores.get, reverse=True)[:limit]

            # 3. Retraction / conflict-change boost when query asks about changes/reasons.
            if _CHANGE_QUERY_RE.search(query_text):
                rows = self.db.execute(
                    """SELECT source_ref FROM memory_docs
                       WHERE owner=? AND work_id=? AND polarity IN ('retraction', 'tentative')
                       ORDER BY updated_at DESC LIMIT ?""",
                    (owner, work_id, limit),
                ).fetchall()
                polarity_ranking = [r["source_ref"] for r in rows]

        fused: dict[str, float] = {}
        for weight, ranking in ((1.0, fts_ranking), (1.15, graph_ranking), (0.6, polarity_ranking)):
            for rank, ref in enumerate(ranking):
                fused[ref] = fused.get(ref, 0.0) + weight / (60.0 + rank + 1.0)
        ordered = sorted(fused, key=fused.get, reverse=True)[:limit]
        conflicts = self.detect_conflicts(owner, work_id, ordered if ordered else None)
        return {
            "refs": ordered,
            "fts5_hits": fts_ranking,
            "graph_hits": graph_ranking,
            "conflicts": conflicts,
            "fts5_enabled": self._fts5_enabled,
        }

    def search(self, owner: str, work_id: str, query: Any, limit: int = 12) -> list[str]:
        return self.search_detailed(owner, work_id, str(query or ""), limit=limit)["refs"]

    def detect_conflicts(self, owner: str, work_id: str, candidate_refs: list[str] | None = None) -> list[dict[str, Any]]:
        """Detect polarity, time-slot, or amount conflicts across distinct evidence sources in one work."""
        with self._lock:
            rows = self.db.execute(
                """SELECT source_ref, node_type, node_value, polarity, time_slot, amount, snippet
                   FROM memory_graph_edges
                   WHERE owner=? AND work_id=? AND node_type IN ('person', 'service', 'venue')""",
                (owner, work_id),
            ).fetchall()
        grouped: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
        ref_filter = set(candidate_refs) if candidate_refs else None
        for row in rows:
            grouped[(row["node_type"], row["node_value"])].append(row)

        conflicts: list[dict[str, Any]] = []
        for (node_type, node_value), entries in grouped.items():
            refs = list(dict.fromkeys(r["source_ref"] for r in entries))
            if len(refs) < 2:
                continue
            if ref_filter and not (set(refs) & ref_filter):
                continue
            polarities = {r["polarity"] for r in entries}
            if "retraction" in polarities and (polarities & {"confirmation", "neutral", "tentative"}):
                conflicts.append({
                    "entity": node_value, "node_type": node_type, "kind": "status_conflict",
                    "values": sorted(polarities), "source_refs": refs[:8],
                    "summary": f"「{node_value}」存在状态变更或撤回（{', '.join(sorted(polarities))}），请以最新有效来源为准",
                })
            slots = list(dict.fromkeys(r["time_slot"] for r in entries if r["time_slot"]))
            if len(slots) >= 2:
                conflicts.append({
                    "entity": node_value, "node_type": node_type, "kind": "time_conflict",
                    "values": slots[:6], "source_refs": refs[:8],
                    "summary": f"「{node_value}」在多条证据中出现不同时间（{' vs '.join(slots[:3])}），可能存在改期冲突",
                })
            amounts = list(dict.fromkeys(r["amount"] for r in entries if r["amount"]))
            if len(amounts) >= 2:
                conflicts.append({
                    "entity": node_value, "node_type": node_type, "kind": "amount_conflict",
                    "values": amounts[:6], "source_refs": refs[:8],
                    "summary": f"「{node_value}」在多条证据中出现不同金额（{' vs '.join(amounts[:3])}），请核对最新费用",
                })
        return conflicts[:12]


class HashDemoEmbedding:
    """Deterministic lexical vectors for offline engineering tests, NOT semantic Qwen."""
    name = "hash-demo-256"
    dimension = 256

    def encode(self, texts, query=False):
        vectors = []
        for text in texts:
            vector = [0.] * self.dimension
            for token in terms(text):
                digest = hashlib.sha256(token.encode()).digest()
                vector[int.from_bytes(digest[:4], "big") % self.dimension] += 1 if digest[4] % 2 else -1
            norm = math.sqrt(sum(x * x for x in vector)) or 1
            vectors.append([x / norm for x in vector])
        return vectors


class QwenEmbedding:
    name = "Qwen/Qwen3-Embedding-0.6B"
    dimension = 1024

    def __init__(self, model_path=None):
        # Explicit local weights; service startup never silently downloads a model.
        if not model_path or not Path(model_path).is_dir():
            raise ValueError("Configure a local Qwen embedding model directory")
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_path, local_files_only=True, trust_remote_code=False)
        self.model.max_seq_length = 4096
        if self.model.get_sentence_embedding_dimension() != self.dimension:
            raise ValueError("Unexpected embedding dimension")

    def encode(self, texts, query=False):
        if query:
            texts = ["Instruct: Retrieve historical evidence relevant to this task.\nQuery: " + t for t in texts]
        return self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()


class LanceIndex:
    def __init__(self, path, encoder_name):
        import lancedb
        self.db = lancedb.connect(str(path))
        self.encoder_name = encoder_name

    def table_name(self, owner, work_id):
        return "memory_" + hashlib.sha256((owner + "\0" + work_id + "\0" + self.encoder_name).encode()).hexdigest()[:32]

    def open(self, name):
        try:
            return self.db.open_table(name)
        except (FileNotFoundError, ValueError) as exc:
            if isinstance(exc, FileNotFoundError) or "was not found" in str(exc):
                return None
            raise

    def put(self, owner, work_id, ref, vector):
        name = self.table_name(owner, work_id)
        row = {"id": hashlib.sha256(ref.encode()).hexdigest(), "source_ref": ref, "vector": vector}
        table = self.open(name)
        if table is None:
            self.db.create_table(name, data=[row])
            return
        table.merge_insert("id").when_matched_update_all().when_not_matched_insert_all().execute([row])

    def search(self, owner, work_id, vector, limit=12):
        table = self.open(self.table_name(owner, work_id))
        if table is None:
            return []
        return [r["source_ref"] for r in table.search(vector).limit(limit).to_list()]

    def delete(self, owner, work_id, ref):
        table = self.open(self.table_name(owner, work_id))
        if table is None:
            return
        # Only generated hex is interpolated, never user input.
        table.delete("id = '" + hashlib.sha256(ref.encode()).hexdigest() + "'")
