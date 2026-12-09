"""추천 점수와 안내 문장 — 전부 코드가 계산한다.

- 품질: LLM 등급(good/fair/poor) → 점수 평균. unknown은 빼고 계산.
- 가격: 품번이 일치한 온라인 최저가 대비 매장 가격. 같거나 싸면 100, 10% 비쌀 때마다 20점 감점.
- 브랜드: 선호 브랜드면 100, 아니면 50. 선호 브랜드를 설정하지 않았으면 빼고 계산.
- 총점: 사용자 가중치(0~5)로 가중 평균. 계산할 수 없는 항목은 빼고 남은 가중치로 다시 나눈다.
  단, 품질을 판단하지 못하면 총점을 내지 않는다.
- 예산·사이즈는 점수가 아니라 조건(통과/미달)으로 따로 알린다.

안내 문장마다 출처(source)를 붙인다: tag=택에 적힌 사실, ai=AI 판단, calc=코드 계산, search=검색 결과.
"""
from app.schemas import Prefs, TagInfo

GRADE_POINTS = {"good": 100, "fair": 60, "poor": 20}


def _won(n: int) -> str:
    return f"{n:,}원"


def quality_score(quality: dict) -> int | None:
    pts = [GRADE_POINTS[g["grade"]] for g in quality.get("grades", []) if g["grade"] in GRADE_POINTS]
    return round(sum(pts) / len(pts)) if pts else None


def price_score(store: int | None, lowest: int | None) -> int | None:
    if not store or not lowest:
        return None
    over = store / lowest - 1.0
    return 100 if over <= 0 else max(0, round(100 - over * 200))


def brand_match(brand: str | None, preferred: list[str]) -> bool | None:
    if not preferred or not brand:
        return None
    b = brand.replace(" ", "").lower()
    return any(p.replace(" ", "").lower() in b or b in p.replace(" ", "").lower() for p in preferred if p.strip())


def size_match(tag: TagInfo, my_sizes: list[str]) -> bool | None:
    label = tag.size.label if tag.size else None
    if not my_sizes or not label:
        return None
    norm = label.replace(" ", "").upper()
    tokens = {t for t in norm.replace("(", " ").replace(")", " ").replace("/", " ").split() if t}
    return any(s.replace(" ", "").upper() in tokens | {norm} for s in my_sizes if s.strip())


def evaluate(tag: TagInfo, prefs: Prefs, quality: dict, price: dict) -> dict:
    store = tag.price.amount_krw if tag.price else None
    # 가격 점수는 같은 품번 정확 일치(status=='ok')일 때만 계산하고, 유사 시세(similar)는 음성 비교 참고용으로만 안내한다
    lowest = price["lowest"]["price_krw"] if price.get("status") == "ok" and price.get("lowest") else None
    bm = brand_match(tag.brand, prefs.preferred_brands)

    parts = {
        "quality": quality_score(quality),
        "price": price_score(store, lowest),
        "brand": None if bm is None else (100 if bm else 50),
    }
    w = prefs.weights.model_dump()
    used = {k: v for k, v in parts.items() if v is not None and w[k] > 0}
    # 품질을 판단하지 못하면 총점을 내지 않는다 (브랜드·가격만으로 낸 점수는 옷의 좋고 나쁨을 말해 주지 못한다)
    total = round(sum(v * w[k] for k, v in used.items()) / sum(w[k] for k in used)) if "quality" in used else None

    lines: list[dict] = []

    def add(text: str, source: str, kind: str = "info"):
        lines.append({"text": text, "source": source, "kind": kind})

    # 1) 총점 (가격택만 찍었을 때는 가격·할인·온라인 비교를 먼저 안내하고, 소재 라벨은 보완 안내)
    if total is None:
        if store:
            if tag.price and tag.price.original_krw and tag.price.original_krw > store:
                pct = round((1 - store / tag.price.original_krw) * 100)
                add(f"매장 할인가 {_won(store)}, 정가 대비 {pct}퍼센트 할인 중입니다.", "tag", "headline")
            else:
                add(f"가격택 확인 완료, 매장 가격은 {_won(store)}입니다.", "tag", "headline")
        else:
            add("소재 정보가 없어 추천 점수를 내지 않았습니다. 소재와 세탁 표시가 있는 라벨을 찍어 주세요.", "calc", "headline")
    else:
        names = {"quality": "품질", "price": "가격", "brand": "브랜드"}
        detail = ", ".join(f"{names[k]} {v}" for k, v in used.items())
        n_graded = sum(g["grade"] in GRADE_POINTS for g in quality.get("grades", []))
        if "quality" in used and n_graded < len(quality["grades"]):
            detail += f". 품질은 {len(quality['grades'])}개 항목 중 {n_graded}개만 판단했습니다"
        missing = [names[k] for k in parts if k not in used and w[k] > 0]
        if missing:
            detail += f". {', '.join(missing)} 점수는 정보가 없어 빠졌습니다"
        add(f"추천 점수 {total}점입니다.", "calc", "headline")
        add(f"항목별 점수: {detail}", "calc")

    # 2) 품질 근거 (좋은 점 → 아쉬운 점)
    graded = [g for g in quality.get("grades", []) if g["grade"] in GRADE_POINTS]
    for g in sorted(graded, key=lambda g: -GRADE_POINTS[g["grade"]]):
        kind = {"good": "pro", "fair": "info", "poor": "con"}[g["grade"]]
        prefix = {"good": "좋은 점", "fair": "보통", "poor": "아쉬운 점"}[g["grade"]]
        add(f"{prefix}, {g['label']}: {g['reason']}", "ai", kind)
    if not quality.get("available"):
        add(quality.get("reason") or "소재 품질은 판단하지 못했습니다.", "ai")

    # 3) 브랜드
    if bm:
        add(f"선호 브랜드 {tag.brand}입니다.", "calc", "pro")

    # 4) 온라인 최저가 / 유사 상품 시세 비교
    st = price.get("status")
    if st == "ok":
        lo = price["lowest"]
        s = f"같은 품번 온라인 최저가 {_won(lo['price_krw'])}, {lo['mall']}."
        if store:
            diff = store - lo["price_krw"]
            if diff > 0:
                s += f" 매장 가격이 {_won(diff)} 더 비쌉니다."
            elif diff < 0:
                s += f" 매장 가격이 {_won(-diff)} 더 쌉니다."
            else:
                s += " 매장 가격과 같습니다."
        add(s, "search", "con" if store and store > lo["price_krw"] else "info")
    elif st == "similar":
        pr = price.get("price_range")
        lo = price.get("lowest")
        if pr and lo:
            lo_p, hi_p = pr["min_krw"], pr["max_krw"]
            s = (
                f"같은 품번은 온라인에서 찾지 못했지만, 비슷한 상품은 온라인에서 {_won(lo_p)}부터 {_won(hi_p)}대에 형성되어 있습니다."
                if lo_p != hi_p
                else f"같은 품번은 없지만 비슷한 상품이 온라인에서 {_won(lo_p)} 정도입니다."
            )
            if store:
                diff = store - lo_p
                if diff > 10_000:
                    s += f" 매장가({_won(store)})보다 온라인 최저 시세가 약 {_won(diff)} 더 저렴한 편입니다."
                elif diff < -10_000:
                    s += f" 지금 매장가({_won(store)})가 온라인 시세보다 유리합니다."
                else:
                    s += " 매장 가격과 온라인 시세가 비슷한 수준입니다."
            add(s, "search", "info")
        else:
            add("같은 품번의 온라인 상품은 찾지 못했습니다.", "search")
    elif st == "not_found":
        add("같은 품번의 온라인 상품을 찾지 못했습니다.", "search")
    elif st == "no_code":
        add("품번이 보이지 않아 온라인 가격은 비교하지 않았습니다.", "search")
    elif st == "error":
        add("온라인 가격 검색에 실패했습니다.", "search")

    # 5) 조건: 예산, 사이즈
    within = None
    if prefs.budget_krw and store:
        within = store <= prefs.budget_krw
        if within:
            add(f"예산 {_won(prefs.budget_krw)} 안입니다.", "calc", "pro")
        else:
            add(f"예산 {_won(prefs.budget_krw)}보다 {_won(store - prefs.budget_krw)} 비쌉니다.", "calc", "con")
    sm = size_match(tag, prefs.my_sizes)
    if sm is not None:
        add("설정한 내 사이즈와 맞습니다." if sm else f"내 사이즈가 아닙니다. 택 표기는 {tag.size.label}입니다.",
            "calc", "pro" if sm else "con")

    return {
        "total": total,
        "parts": parts,
        "weights": w,
        "within_budget": within,
        "size_match": sm,
        "brand_match": bm,
        "lines": lines,
    }
