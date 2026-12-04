"""네이버 쇼핑 검색 API로 같은 품번의 온라인 최저가를 찾는다.

같은 상품인지는 품번 문자열 일치로 확인한다(영숫자만 남겨 비교). 품번이 일치하지 않는
'비슷한 상품'은 가격 비교에 쓰지 않는다 — 다른 상품 가격을 최저가로 말하는 것이 더 해롭다.
문서: https://developers.naver.com/docs/serviceapi/search/shopping/shopping.md
"""
import html
import json
import re
import time
import urllib.parse
import urllib.request
from functools import lru_cache

from app.config import NAVER_CLIENT_ID, NAVER_CLIENT_SECRET

API = "https://openapi.naver.com/v1/search/shop.json"
MIN_CODE_LEN = 6  # 너무 짧은 품번은 다른 상품과 우연히 겹친다


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def code_variants(code: str) -> list[str]:
    """택 품번 → 검색할 후보. 'CY4-WE0866-010-100(L)' → 전체, 사이즈·색상 꼬리를 뗀 앞부분 순."""
    base = re.sub(r"\(.*?\)", "", code).strip(" -/")
    parts = [p for p in re.split(r"[-\s/_]+", base) if p]
    out: list[str] = []
    for n in range(len(parts), 0, -1):
        v = "-".join(parts[:n])
        if len(_norm(v)) >= MIN_CODE_LEN and v not in out:
            out.append(v)
    return out


def _clean_title(t: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", t))


@lru_cache(maxsize=256)
def _search(query: str) -> tuple[dict, ...]:
    url = f"{API}?{urllib.parse.urlencode({'query': query, 'display': 40, 'sort': 'sim'})}"
    req = urllib.request.Request(
        url, headers={"X-Naver-Client-Id": NAVER_CLIENT_ID, "X-Naver-Client-Secret": NAVER_CLIENT_SECRET}
    )
    with urllib.request.urlopen(req, timeout=6) as r:
        return tuple(json.loads(r.read())["items"])


def find_lowest_price(brand: str | None, product_code: str | None) -> dict:
    """반환 status: ok | not_found | no_code | no_key | error"""
    base = {"status": "", "query": None, "matches": [], "lowest": None}
    if not product_code or not code_variants(product_code):
        return {**base, "status": "no_code"}
    if not (NAVER_CLIENT_ID and NAVER_CLIENT_SECRET):
        return {**base, "status": "no_key"}

    t0 = time.perf_counter()
    try:
        for v in code_variants(product_code):
            query = f"{brand} {v}" if brand else v
            items = _search(query)
            key = _norm(v)
            matches = []
            for it in items:
                title = _clean_title(it.get("title", ""))
                if key in _norm(title) and it.get("lprice"):
                    matches.append({
                        "title": title,
                        "mall": it.get("mallName") or "네이버",
                        "price_krw": int(it["lprice"]),
                        "link": it.get("link"),
                        "image": it.get("image"),
                    })
            if matches:
                matches.sort(key=lambda m: m["price_krw"])
                return {**base, "status": "ok", "query": query, "matched_code": v, "matches": matches[:5],
                        "lowest": matches[0], "latency_s": round(time.perf_counter() - t0, 2)}
        return {**base, "status": "not_found", "query": query, "latency_s": round(time.perf_counter() - t0, 2)}
    except Exception as e:
        return {**base, "status": "error", "error": str(e)[:200]}
