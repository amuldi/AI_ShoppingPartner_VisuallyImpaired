"""온라인 최저가·유사 상품 시세 비교. SerpAPI(구글 쇼핑 + 구글 웹 검색)를 쓰고, 네이버 키가 있으면 네이버를 먼저 쓴다.

1단계(정확 일치): 품번 문자열 일치로 같은 상품의 온라인 최저가를 찾는다(status='ok').
2단계(유사 시세): 품번이 없거나 온라인에 동일 품번이 없을 때(단종·매장 전용·가격택 없음),
  브랜드 + 품명/카테고리로 비슷한 상품의 온라인 가격대와 추천 후보를 찾아 비교한다(status='similar').
  정확 일치와 유사 시세는 status로 명확히 구분해 혼동하지 않게 한다.
"""
import html
import json
import re
import time
import urllib.parse
import urllib.request
from functools import lru_cache

from app.config import NAVER_CLIENT_ID, NAVER_CLIENT_SECRET, SERPAPI_KEY

API = "https://openapi.naver.com/v1/search/shop.json"
MIN_CODE_LEN = 6  # 너무 짧은 품번은 다른 상품과 우연히 겹친다
PRICE_KRW_RE = re.compile(r"(\d{1,3}(?:,\d{3})+)\s*원")
PRICE_MAN_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*만\s*(?:(\d{1,3})\s*천)?\s*원")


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


def available() -> bool:
    return bool(SERPAPI_KEY or (NAVER_CLIENT_ID and NAVER_CLIENT_SECRET))


def _extract_prices_krw(text: str) -> list[int]:
    """텍스트에서 한국 원화 가격(5,000원 ~ 5,000,000원 범위)을 추출한다."""
    out: list[int] = []
    for m in PRICE_KRW_RE.findall(text):
        v = int(m.replace(",", ""))
        if 5_000 <= v <= 5_000_000 and v not in out:
            out.append(v)
    for man_s, cheon_s in PRICE_MAN_RE.findall(text):
        v = int(round(float(man_s) * 10_000)) + (int(cheon_s) * 1_000 if cheon_s else 0)
        if 5_000 <= v <= 5_000_000 and v not in out:
            out.append(v)
    return out


@lru_cache(maxsize=256)
def _serp(query: str) -> tuple[dict, ...]:
    """SerpAPI 구글 쇼핑(한국) → 네이버 응답과 같은 모양(title, mallName, lprice, link, image)으로 바꾼다."""
    params = {"engine": "google_shopping", "q": query, "gl": "kr", "hl": "ko", "api_key": SERPAPI_KEY}
    with urllib.request.urlopen(f"https://serpapi.com/search.json?{urllib.parse.urlencode(params)}", timeout=8) as r:
        data = json.loads(r.read())
    err = data.get("error")
    if err:
        if "hasn't returned any results" in err.lower() or "no results" in err.lower():
            return ()
        raise RuntimeError(err)
    out = []
    for it in data.get("shopping_results", []):
        price = it.get("extracted_price")
        if price and int(price) >= 5_000:
            out.append({"title": it.get("title", ""), "mallName": it.get("source"), "lprice": int(price),
                        "link": it.get("product_link") or it.get("link"), "image": it.get("thumbnail")})
    return tuple(out)


@lru_cache(maxsize=256)
def _serp_web(query: str, num: int = 6) -> tuple[dict, ...]:
    """SerpAPI 구글 웹 검색(한국). 구글 쇼핑에 안 잡히는 국내 쇼핑몰·시세·추천 상품 가격을 찾는다."""
    params = {"engine": "google", "q": query, "gl": "kr", "hl": "ko", "num": num, "api_key": SERPAPI_KEY}
    with urllib.request.urlopen(f"https://serpapi.com/search.json?{urllib.parse.urlencode(params)}", timeout=8) as r:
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
            "mallName": it.get("source") or it.get("displayed_link") or "온라인 쇼핑몰",
            "link": it.get("link"),
        })
    return tuple(out)


def _search(query: str) -> tuple[dict, ...]:
    if NAVER_CLIENT_ID and NAVER_CLIENT_SECRET:
        return _naver(query)
    return _serp(query)


@lru_cache(maxsize=256)
def _naver(query: str) -> tuple[dict, ...]:
    url = f"{API}?{urllib.parse.urlencode({'query': query, 'display': 40, 'sort': 'sim'})}"
    req = urllib.request.Request(
        url, headers={"X-Naver-Client-Id": NAVER_CLIENT_ID, "X-Naver-Client-Secret": NAVER_CLIENT_SECRET}
    )
    with urllib.request.urlopen(req, timeout=6) as r:
        return tuple(json.loads(r.read())["items"])


def find_similar_online_prices(
    brand: str | None,
    product_name: str | None = None,
    category: str | None = None,
) -> dict:
    """품번이 없거나 단종됐을 때 같은 브랜드·종류 상품의 온라인 시세와 유사 추천 후보를 찾는다."""
    base = {"status": "not_found", "query": None, "matches": [], "lowest": None, "similar_items": []}
    if not SERPAPI_KEY:
        return {**base, "status": "no_key"}

    # 브랜드만 있고 품명·옷 종류가 전혀 없으면 엉뚱한 카테고리(예: 바지인데 원피스)가 비교될 수 있으므로 생략
    if not (product_name and product_name.strip()) and not (category and category.strip()):
        return base
    parts = [p.strip() for p in [brand or "", product_name or "", category or ""] if p and p.strip()]
    if not parts:
        return base
    query = " ".join(parts) + " 가격 최저가"
    t0 = time.perf_counter()
    try:
        items = _serp_web(query, num=6)
        if not items and product_name and brand:
            # 영문 품명이 너무 구체적이면 브랜드 + 카테고리/핵심 단어로 한 번 더 넓게 검색
            fallback_q = f"{brand} {category or product_name.split()[-1]} 가격 추천"
            items = _serp_web(fallback_q, num=6)
            query = fallback_q

        similar: list[dict] = []
        all_prices: list[int] = []
        for it in items:
            text = f"{it['title']} {it['snippet']}"
            prices = _extract_prices_krw(text)
            best_p = min(prices) if prices else None
            if best_p:
                all_prices.append(best_p)
            similar.append({
                "title": _clean_title(it["title"]),
                "mall": it["mallName"],
                "price_krw": best_p,
                "snippet": it["snippet"][:140],
                "link": it["link"],
            })

        priced = [s for s in similar if s["price_krw"]]
        priced.sort(key=lambda x: x["price_krw"])
        if priced:
            return {
                "status": "similar",
                "query": query,
                "matches": priced[:5],
                "lowest": {
                    "title": priced[0]["title"],
                    "mall": priced[0]["mall"],
                    "price_krw": priced[0]["price_krw"],
                    "link": priced[0]["link"],
                },
                "price_range": {"min_krw": min(all_prices), "max_krw": max(all_prices)},
                "similar_items": similar[:5],
                "latency_s": round(time.perf_counter() - t0, 2),
            }
        if similar:
            return {
                "status": "similar",
                "query": query,
                "matches": [],
                "lowest": None,
                "price_range": None,
                "similar_items": similar[:4],
                "latency_s": round(time.perf_counter() - t0, 2),
            }
        return {**base, "query": query, "latency_s": round(time.perf_counter() - t0, 2)}
    except Exception as e:
        return {**base, "status": "error", "query": query, "error": str(e)[:200]}


def find_lowest_price(
    brand: str | None,
    product_code: str | None,
    product_name: str | None = None,
    category: str | None = None,
) -> dict:
    """반환 status: ok(정확 일치) | similar(유사 상품 온라인 시세) | not_found | no_code | no_key | error"""
    base = {"status": "", "query": None, "matches": [], "lowest": None}
    if not available():
        return {**base, "status": "no_key"}

    t0 = time.perf_counter()
    last_query = None
    had_error = None

    # 1) 품번 정확 일치 검색
    if product_code and code_variants(product_code):
        try:
            for v in code_variants(product_code)[:2]:
                queries = [f"{brand} {v}"] if brand else [v]
                if brand and len(_norm(v)) >= 8:
                    queries.append(v)
                key = _norm(v)
                for query in queries:
                    last_query = query
                    try:
                        items = _search(query)
                    except Exception as e:
                        had_error = str(e)[:200]
                        continue
                    matches = []
                    for it in items:
                        title = _clean_title(it.get("title", ""))
                        if key in _norm(title) and it.get("lprice"):
                            matches.append({
                                "title": title,
                                "mall": it.get("mallName") or "온라인 쇼핑몰",
                                "price_krw": int(it["lprice"]),
                                "link": it.get("link"),
                                "image": it.get("image"),
                            })
                    if matches:
                        matches.sort(key=lambda m: m["price_krw"])
                        return {**base, "status": "ok", "query": query, "matched_code": v, "matches": matches[:5],
                                "lowest": matches[0], "latency_s": round(time.perf_counter() - t0, 2)}

            # 구글 쇼핑에 없으면 국내 웹 검색으로 동일 품번 가격을 한 번 더 확인
            if SERPAPI_KEY:
                v0 = code_variants(product_code)[0]
                web_q = f"{brand} {v0} 가격" if brand else f"{v0} 가격"
                last_query = web_q
                key0 = _norm(v0)
                web_items = _serp_web(web_q, num=5)
                web_matches = []
                for it in web_items:
                    combined = f"{it['title']} {it['snippet']}"
                    if key0 in _norm(combined):
                        prices = _extract_prices_krw(combined)
                        if prices:
                            web_matches.append({
                                "title": _clean_title(it["title"]),
                                "mall": it["mallName"],
                                "price_krw": min(prices),
                                "link": it["link"],
                                "image": None,
                            })
                if web_matches:
                    web_matches.sort(key=lambda m: m["price_krw"])
                    return {**base, "status": "ok", "query": web_q, "matched_code": v0, "matches": web_matches[:5],
                            "lowest": web_matches[0], "latency_s": round(time.perf_counter() - t0, 2)}
        except Exception as e:
            had_error = str(e)[:200]

    # 2) 품번이 없거나 동일 품번 판매처가 없으면 → 같은 브랜드/품명/종류 유사 상품 온라인 시세 비교
    if brand or product_name or category:
        sim = find_similar_online_prices(brand=brand, product_name=product_name, category=category)
        if sim.get("status") == "similar":
            return sim

    if not product_code or not code_variants(product_code):
        return {**base, "status": "no_code"}
    if had_error:
        return {**base, "status": "error", "query": last_query, "error": had_error,
                "latency_s": round(time.perf_counter() - t0, 2)}
    return {**base, "status": "not_found", "query": last_query, "latency_s": round(time.perf_counter() - t0, 2)}
