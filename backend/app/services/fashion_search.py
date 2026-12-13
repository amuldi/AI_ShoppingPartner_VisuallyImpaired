"""유행하는 옷, 특정 매장(무신사·유니클로 등) 인기 상품, 옷의 소재·성분 검색 (SerpAPI Google Search).

Google Shopping은 일반 한국어 구문 검색 시 비의류 잡음이 많아,
실제 한국 쇼핑 매거진·랭킹·상품 페이지가 정확히 잡히는 Google 웹 검색(engine=google)을 쓴다.
"""
from datetime import datetime
from functools import lru_cache
import json
import re
import time
import urllib.parse
import urllib.request

from app.config import SERPAPI_KEY
from app.services import knowledge

FIBER_WORDS = (
    "면", "코튼", "폴리에스터", "폴리", "나일론", "울", "모", "캐시미어", "아크릴",
    "레이온", "린넨", "마", "실크", "견", "폴리우레탄", "스판덱스", "스판", "엘라스탄",
    "거위솜털", "오리솜털", "구스다운", "덕다운", "솜털", "깃털", "플리스", "기모",
    "테리", "트윌", "데님", "코듀로이", "에어로히트", "히트텍", "텐셀", "모달", "비스코스",
)
PRICE_RE = re.compile(r"\d{1,3}(?:,\d{3})+원")
FIBER_PCT_RE = re.compile(
    r"(?:면|코튼|폴리에스터|나일론|울|모|캐시미어|아크릴|레이온|린넨|실크|폴리우레탄|스판덱스|스판|거위솜털|오리솜털|솜털|깃털|모달|텐셀|비스코스)\s*\d{1,3}(?:\.\d+)?%"
)


def _season_label() -> str:
    now = datetime.now()
    m = now.month
    season = "겨울" if m in (12, 1, 2) else "봄" if m in (3, 4, 5) else "여름" if m in (6, 7, 8) else "가을"
    return f"{now.year} {season}"


def available() -> bool:
    return bool(SERPAPI_KEY)


@lru_cache(maxsize=128)
def _google_search(query: str, num: int = 6) -> tuple[dict, ...]:
    params = {"engine": "google", "q": query, "gl": "kr", "hl": "ko", "num": num, "api_key": SERPAPI_KEY}
    url = f"https://serpapi.com/search.json?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=8) as r:
        data = json.loads(r.read())
    err = data.get("error")
    if err:
        if "hasn't returned any results" in err.lower() or "no results" in err.lower():
            return ()
        raise RuntimeError(err)
    out = []
    for it in data.get("organic_results", [])[:num]:
        out.append({
            "title": it.get("title", ""),
            "snippet": it.get("snippet", ""),
            "source": it.get("source") or it.get("displayed_link", ""),
            "link": it.get("link", ""),
        })
    return tuple(out)


def _extract_highlights(items: tuple[dict, ...]) -> tuple[list[str], list[str]]:
    prices: list[str] = []
    materials: list[str] = []
    for it in items:
        text = f"{it.get('title', '')} {it.get('snippet', '')}"
        for p in PRICE_RE.findall(text):
            if p not in prices:
                prices.append(p)
        for m in FIBER_PCT_RE.findall(text):
            if m not in materials:
                materials.append(m)
        for fw in FIBER_WORDS:
            # '모'·'면'·'마' 같은 한 글자 단어는 다른 낱말에 섞여 잡음이 많아 제외한다(혼용률 표기 'N%'는 위에서 따로 잡는다)
            if len(fw) >= 2 and fw != "폴리" and fw in text and fw not in materials:
                materials.append(fw)
    return prices[:6], materials[:10]


def search_fashion_trends(
    store: str | None = None,
    category: str | None = None,
    style_keywords: str | None = None,
    budget_krw: int | None = None,
) -> dict:
    """유행하는 옷 또는 특정 매장의 인기·베스트셀러 의류와 소재 정보를 검색한다. 예산이 있으면 그 안의 가격을 따로 알려 준다."""
    if not available():
        return {"status": "no_key", "results": [], "materials_found": []}

    t0 = time.perf_counter()
    season = _season_label()
    parts: list[str] = []
    if store:
        parts.append(store.strip())
        parts.append("인기 베스트셀러 추천")
    else:
        parts.append(f"{season} 유행하는 옷 패션 트렌드 추천")
    if category:
        parts.append(category.strip())
    if style_keywords:
        parts.append(style_keywords.strip())
    if budget_krw:
        parts.append(f"{budget_krw // 10_000}만원 이하 가격")
    parts.append("소재 원단")
    query = " ".join(p for p in parts if p)

    try:
        items = _google_search(query, num=6)
        # 너무 구체적이라 결과가 적으면 스타일 키워드를 빼고 한 번 더 넓게 검색
        if len(items) < 2 and style_keywords:
            broader = " ".join(p for p in [store or f"{season} 유행하는 옷", "인기 추천", category or ""] if p)
            items = _google_search(broader, num=6)
            query = broader
        prices, materials = _extract_highlights(items)
        within = [p for p in prices if budget_krw and int(p.replace(",", "").rstrip("원")) <= budget_krw]
        return {
            "status": "ok" if items else "not_found",
            "season": season,
            "budget_krw": budget_krw,
            "prices_within_budget": within,
            "query": query,
            "results": [{"title": i["title"], "snippet": i["snippet"], "source": i["source"]} for i in items[:5]],
            "prices_found": prices,
            "materials_found": materials,
            "latency_s": round(time.perf_counter() - t0, 2),
        }
    except Exception as e:
        return {"status": "error", "query": query, "error": str(e)[:200], "results": []}


def search_product_materials(product_name: str, store: str | None = None) -> dict:
    """특정 의류 상품의 소재·혼용률(성분)을 검색하고 기준표(RAG)로 특성을 함께 조회한다."""
    if not available():
        return {"status": "no_key", "results": [], "materials_found": [], "fiber_knowledge": []}

    t0 = time.perf_counter()
    query = " ".join(p for p in [(store or "").strip(), product_name.strip(), "소재 혼용률 겉감 원단"] if p)
    try:
        items = _google_search(query, num=5)
        prices, materials = _extract_highlights(items)
        # 감지된 섬유 키워드로 내부 기준표(RAG)에서도 착용감/관리 근거를 함께 가져온다
        rag_fibers = [m.split()[0] for m in materials if len(m.split()[0]) >= 1][:4]
        fiber_docs = []
        if rag_fibers:
            chunks, _ = knowledge.retrieve(rag_fibers, "기타", k=3)
            fiber_docs = [{"title": c.title, "text": c.text} for c in chunks[:3] if not c.is_rule]
        return {
            "status": "ok" if items else "not_found",
            "query": query,
            "results": [{"title": i["title"], "snippet": i["snippet"]} for i in items[:4]],
            "prices_found": prices,
            "materials_found": materials,
            "fiber_knowledge": fiber_docs,
            "latency_s": round(time.perf_counter() - t0, 2),
        }
    except Exception as e:
        return {"status": "error", "query": query, "error": str(e)[:200], "results": []}
