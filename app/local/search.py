"""本地持久化检索：字词哈希向量、BM25 和 RRF，仅用于无服务演示。"""
from contextlib import contextmanager
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3


DIM = 1024


def tokens(text: str) -> list[str]:
    result = re.findall(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", text.lower())
    for part in re.findall(r"[一-鿿]+", text):
        result.extend(part[i:i + 2] for i in range(len(part) - 1))
        if len(part) == 1:
            result.append(part)
    return result


def hash_embedding(text: str) -> list[float]:
    vector = [0.0] * DIM
    for token, frequency in Counter(tokens(text)).items():
        index = int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "little") % DIM
        vector[index] += 1 + math.log(frequency)
    norm = math.sqrt(sum(v * v for v in vector)) or 1
    return [v / norm for v in vector]


def relevance(query: str, document: str) -> float:
    query_terms = set(tokens(query))
    if not query_terms:
        return 0.0
    overlap = len(query_terms.intersection(tokens(document))) / len(query_terms)
    return min(1.0, overlap)


class LocalIndex:
    def __init__(self, path: str):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS collections (name TEXT PRIMARY KEY)")
            conn.execute("CREATE TABLE IF NOT EXISTS vectors (collection TEXT, id INTEGER, payload TEXT NOT NULL, PRIMARY KEY(collection,id))")

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.path, timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            with conn:
                yield conn
        finally:
            conn.close()

    def ensure(self, collection):
        with self._connection() as conn:
            conn.execute("INSERT OR IGNORE INTO collections(name) VALUES (?)", (collection,))

    def has_collection(self, collection):
        with self._connection() as conn:
            return conn.execute("SELECT 1 FROM collections WHERE name=?", (collection,)).fetchone() is not None

    def load_collection(self, collection):
        self.ensure(collection)

    def upsert(self, collection, rows):
        self.ensure(collection)
        with self._connection() as conn:
            conn.executemany("INSERT OR REPLACE INTO vectors VALUES (?,?,?)",
                             [(collection, row["id"], json.dumps(row, ensure_ascii=False)) for row in rows])

    def flush(self, collection):
        pass

    def query(self, collection, filter, output_fields):
        if output_fields != ["count(*)"] or filter != "id >= 0":
            raise ValueError("本地索引只支持本应用的计数查询")
        return [{"count(*)": len(self._rows(collection))}]

    def drop_collection(self, collection):
        with self._connection() as conn:
            conn.execute("DELETE FROM vectors WHERE collection=?", (collection,))
            conn.execute("DELETE FROM collections WHERE name=?", (collection,))

    def close(self):
        pass

    def _rows(self, collection, category=None):
        with self._connection() as conn:
            rows = [json.loads(r[0]) for r in conn.execute("SELECT payload FROM vectors WHERE collection=? ORDER BY id", (collection,))]
        return [r for r in rows if category is None or r.get("category") == category]

    def ranked(self, collection, query, field, limit, category=None):
        rows = self._rows(collection, category)
        if field == "dense":
            norm = math.sqrt(sum(v * v for v in query)) or 1
            scores = []
            for row in rows:
                vector = row["dense"]
                vn = math.sqrt(sum(v * v for v in vector)) or 1
                score = sum(a * b for a, b in zip(query, vector)) / (norm * vn)
                scores.append((row, score))
        else:
            documents = [Counter(tokens(row["text"])) for row in rows]
            average = sum(sum(doc.values()) for doc in documents) / (len(rows) or 1) or 1
            terms = set(tokens(query))
            df = {term: sum(term in doc for doc in documents) for term in terms}
            scores = []
            for row, doc in zip(rows, documents):
                score = 0.0
                length = sum(doc.values())
                for term in terms:
                    frequency = doc.get(term, 0)
                    inverse = math.log(1 + (len(rows) - df[term] + .5) / (df[term] + .5))
                    score += inverse * frequency * 2.5 / (frequency + 1.5 * (.25 + .75 * length / average))
                scores.append((row, score))
        scores.sort(key=lambda item: item[1], reverse=True)
        return [{**{k: v for k, v in row.items() if k not in ("dense", "text")}, "score": float(score)}
                for row, score in scores[:limit] if score > 0]

    def search(self, collection, data, anns_field, limit, output_fields, search_params, filter=""):
        category = None
        if filter:
            match = re.fullmatch(r'category == "(.*)"', filter)
            if not match:
                raise ValueError("不支持的本地过滤表达式")
            category = match[1]
        hits = self.ranked(collection, data[0], anns_field, limit, category)
        return [[{"id": h["id"], "distance": h["score"], "entity": h} for h in hits]]

    def hybrid(self, collection, vector, text, top_k, recall, category=None):
        merged = {}
        scores = Counter()
        for hits in [self.ranked(collection, vector, "dense", recall, category),
                     self.ranked(collection, text, "sparse", recall, category)]:
            for rank, hit in enumerate(hits, 1):
                merged[hit["id"]] = hit
                scores[hit["id"]] += 1 / (60 + rank)
        return [{**merged[identifier], "score": score} for identifier, score in scores.most_common(top_k)]
