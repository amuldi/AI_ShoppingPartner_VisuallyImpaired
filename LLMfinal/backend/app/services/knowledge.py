"""기준표 검색 (RAG의 Retrieval).

하이브리드 검색: 메타데이터 일치(택의 섬유·옷 종류) 가산점 + 임베딩(기본 gemini-embedding-001) 코사인 유사도.
문서 임베딩은 한 번 계산해 data/knowledge/index_<모델>.json에 캐시한다(문서 내용이 바뀌면 다시 계산).
임베딩 호출이 실패하면 메타데이터 일치만으로 고른다.
"""
import hashlib
import json
import math
import threading
from dataclasses import dataclass
from functools import lru_cache

from app.config import DATA_DIR, EMBED_MODEL
from app.services import gemini
from app.services.qwen import embed_local

KB_PATH = DATA_DIR / "knowledge" / "criteria.json"
INDEX_PATH = DATA_DIR / "knowledge" / f"index_{EMBED_MODEL.replace(':', '_')}.json"
META_BONUS = 0.25  # 섬유·옷 종류가 직접 일치하는 문서 가산점
_lock = threading.Lock()


@dataclass(frozen=True)
class Chunk:
    id: str
    title: str
    text: str
    fibers: tuple[str, ...]
    garments: tuple[str, ...]

    @property
    def is_rule(self) -> bool:  # 섬유·옷 종류와 무관한 일반 규칙
        return not self.fibers and not self.garments


@lru_cache
def load_chunks() -> tuple[Chunk, ...]:
    raw = json.loads(KB_PATH.read_text())
    return tuple(
        Chunk(c["id"], c["title"], c["text"], tuple(c["fibers"]), tuple(c["garments"])) for c in raw["chunks"]
    )


def _digest(c: Chunk) -> str:
    return hashlib.sha1(f"{c.title}\n{c.text}".encode()).hexdigest()[:12]


def _embed(texts: list[str], task_type: str) -> list[list[float]]:
    if EMBED_MODEL.startswith("gemini"):
        return gemini.embed(texts, EMBED_MODEL, task_type)
    return embed_local(texts, EMBED_MODEL, is_query=task_type == "RETRIEVAL_QUERY")


def _doc_vectors() -> dict[str, list[float]]:
    with _lock:
        chunks = load_chunks()
        cache = json.loads(INDEX_PATH.read_text()) if INDEX_PATH.exists() else {}
        missing = [c for c in chunks if cache.get(c.id, {}).get("digest") != _digest(c)]
        if missing:
            vecs = _embed([f"{c.title}\n{c.text}" for c in missing], "RETRIEVAL_DOCUMENT")
            for c, v in zip(missing, vecs):
                cache[c.id] = {"digest": _digest(c), "vec": v}
            INDEX_PATH.write_text(json.dumps(cache))
        return {c.id: cache[c.id]["vec"] for c in chunks}


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) or 1.0)


def _fiber_hit(chunk_fibers: tuple[str, ...], fibers: set[str]) -> bool:
    # '오리솜털'처럼 택 표기가 더 구체적이어도 '솜털' 문서에 걸리도록 부분 일치도 본다
    return any(cf == f or (len(cf) >= 2 and cf in f) for cf in chunk_fibers for f in fibers)


def retrieve(fibers: list[str], garment: str, k: int = 7) -> tuple[list[Chunk], dict]:
    """반환: (문서 목록, 검색 meta). 일반 규칙 문서는 점수와 무관하게 포함한다."""
    chunks = load_chunks()
    fset = set(fibers)
    meta_hit = {c.id: _fiber_hit(c.fibers, fset) or garment in c.garments for c in chunks}
    query = f"{garment} 의류, 소재 {', '.join(fibers) or '정보 없음'}의 내구성, 보풀, 관리, 착용감, 용도 적합성"

    method = "hybrid"
    try:
        docs = _doc_vectors()
        q = _embed([query], "RETRIEVAL_QUERY")[0]
        sim = {c.id: _cos(q, docs[c.id]) for c in chunks}
    except Exception:  # 임베딩 실패 → 메타데이터만
        method = "metadata_only"
        sim = {c.id: 0.0 for c in chunks}

    score = {c.id: sim[c.id] + (META_BONUS if meta_hit[c.id] else 0.0) for c in chunks}
    ranked = sorted((c for c in chunks if not c.is_rule), key=lambda c: score[c.id], reverse=True)
    if method == "metadata_only":
        ranked = [c for c in ranked if meta_hit[c.id]]
    picked = ranked[:k] + [c for c in chunks if c.is_rule]
    return picked, {
        "method": method,
        "query": query,
        "hits": [{"id": c.id, "score": round(score[c.id], 3)} for c in picked],
    }
