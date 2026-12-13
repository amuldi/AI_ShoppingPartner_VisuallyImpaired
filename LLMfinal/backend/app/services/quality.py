"""소재 품질 판정: 기준표 검색(RAG) → LLM이 항목별 등급과 근거만 출력.

점수는 여기서 만들지 않는다. 등급 → 점수 변환과 가중치 계산은 scoring.py(코드)가 한다.
"""
from app.schemas import Criterion, CriterionGrade, GarmentType, Grade, QualityJudgment, TagInfo
from app.services.knowledge import _fiber_hit, load_chunks, retrieve
from app.services.llm_router import generate_structured

CRITERION_KO = {
    Criterion.durability: "내구성·보풀",
    Criterion.care: "관리 편의",
    Criterion.comfort: "착용감",
    Criterion.fitness: "용도 적합성",
}

FITNESS_FOCUS = {
    GarmentType.padding: "보온성(충전재)",
    GarmentType.coat: "보온성과 겉감 품질",
    GarmentType.knit: "보풀·늘어남 없이 오래 입기",
    GarmentType.shirt: "구김과 통기성",
    GarmentType.tshirt: "세탁 후 수축·형태 유지",
    GarmentType.pants: "마모 강도와 활동성",
    GarmentType.sports: "속건성과 신축성",
    GarmentType.dress: "드레이프와 구김",
    GarmentType.other: "일상 착용",
}

SYSTEM_PROMPT = """너는 의류 소재 품질을 판정하는 도구다. 사용자는 저시력자이며 매장에서 구매를 판단하는 중이다.

규칙:
1. 반드시 [기준 문서]에 적힌 내용만 근거로 판정한다. 문서에 없는 지식으로 판단하지 않는다.
2. 네 항목(durability, care, comfort, fitness)마다 good/fair/poor/unknown 중 하나를 고르고,
   근거 문장 한 개와 근거로 쓴 문서 id를 적는다.
3. 근거가 부족하면 unknown으로 둔다. 특히 care는 세탁 표시가 없으면 소재 문서에 관리 내용이 있을 때만 판정한다.
4. 원단 두께, 봉제, 촉감처럼 택만으로 알 수 없는 것은 판단하지 않는다.
5. 브랜드와 가격은 고려하지 않는다(다른 단계가 계산한다).
6. 혼용률이 가장 높은 섬유와 옷 종류에서 중요한 부위를 중심으로 판단한다. 10% 이하로 섞인 섬유의 장점은 크게 보지 않는다.
   durability와 comfort는 겉감(부위 구분이 없으면 본체) 기준이다. 안감·배색·주머니감만으로 판정하지 않는다.
   패딩의 fitness(보온)는 충전재 기준이다.
7. 근거 문장은 쉬운 한국어 '~합니다'체 한 문장이다. 택에 적힌 혼용률 외에는 숫자를 쓰지 않는다.
   점수나 '몇 점' 같은 표현은 쓰지 않는다."""

# 옷 종류 추정용 키워드 (품명에서 찾는다)
# 순서가 우선순위다. T-SHIRT가 shirt에 먼저 걸리지 않게 티셔츠를 셔츠보다 앞에 둔다. ("버튼다운 셔츠" 때문에 "다운" 단독은 쓰지 않는다)
_KEYWORDS: list[tuple[GarmentType, tuple[str, ...]]] = [
    (GarmentType.padding, ("패딩", "덕다운", "구스다운", "푸퍼", "puffer", "padding")),
    (GarmentType.tshirt, ("티셔츠", "맨투맨", "후드", "반팔", "긴팔", "t-shirt", "tee", "sweatshirt", "hoodie")),
    (GarmentType.coat, ("코트", "재킷", "자켓", "블레이저", "coat", "jacket", "blazer")),
    (GarmentType.knit, ("니트", "스웨터", "가디건", "카디건", "knit", "sweater", "cardigan")),
    (GarmentType.shirt, ("셔츠", "블라우스", "남방", "shirt", "blouse")),
    (GarmentType.pants, ("바지", "팬츠", "청바지", "데님", "슬랙스", "pants", "jeans", "denim", "slacks")),
    (GarmentType.sports, ("트레이닝", "레깅스", "운동", "러닝", "요가", "training", "leggings", "running")),
    (GarmentType.dress, ("원피스", "스커트", "치마", "dress", "skirt")),
]
_DOWN = ("솜털", "깃털")


def guess_garment(tag: TagInfo) -> GarmentType:
    """품명 키워드와 소재 부위로 옷 종류를 추정한다. 충전재에 다운이 있으면 패딩."""
    for part in tag.composition:
        if part.part.startswith("충전재") or any(d in f.fiber for f in part.fibers for d in _DOWN):
            return GarmentType.padding
    name = (tag.product_name or "").lower()
    for gt, words in _KEYWORDS:
        if name and any(w in name for w in words):
            return gt
    return GarmentType.other


def all_fibers(tag: TagInfo) -> list[str]:
    seen: list[str] = []
    for part in tag.composition:
        for f in part.fibers:
            if f.fiber not in seen:
                seen.append(f.fiber)
    return seen


MAIN_PARTS = ("겉감", "본체")
JUDGE_PARTS = MAIN_PARTS + ("충전재",)


def main_fibers(tag: TagInfo) -> list[str]:
    """내구성·착용감 판정 기준 섬유 (겉감/본체, 부위 표기가 없으면 첫 부위)"""
    parts = [p for p in tag.composition if p.part.startswith(MAIN_PARTS)] or tag.composition[:1]
    return list(dict.fromkeys(f.fiber for p in parts for f in p.fibers))


def judged_fibers(tag: TagInfo) -> list[str]:
    """기준표 검색에 쓸 섬유: 겉감·본체·충전재. 안감·배색·주머니감에만 있는 섬유는 판정 근거가 아니므로 뺀다."""
    parts = [p for p in tag.composition if p.part.startswith(JUDGE_PARTS)] or tag.composition[:1]
    return list(dict.fromkeys(f.fiber for p in parts for f in p.fibers))


def _describe(tag: TagInfo, garment: GarmentType) -> str:
    lines = [f"옷 종류: {garment.value} (용도 적합성은 '{FITNESS_FOCUS[garment]}' 기준)"]
    for part in tag.composition:
        fibers = ", ".join(f"{f.fiber} {f.percent:g}%" if f.percent is not None else f.fiber for f in part.fibers)
        lines.append(f"소재 - {part.part}: {fibers}")
    # 작은 로컬 모델이 안감·충전재 섬유를 겉감 장점으로 잘못 쓰는 일이 있어(실측), 판정 기준 부위를 코드가 미리 정리해 준다.
    def fibers_of(prefixes: tuple[str, ...]) -> str:
        picked = [p for p in tag.composition if p.part.startswith(prefixes)]
        return "; ".join(
            ", ".join(f"{f.fiber} {f.percent:g}%" if f.percent is not None else f.fiber for f in p.fibers) for p in picked
        )
    main = fibers_of(("겉감", "본체")) or (
        ", ".join(f"{f.fiber}" for f in tag.composition[0].fibers) if tag.composition else ""
    )
    lines.append(f"▶ 내구성·착용감 판정 기준(겉감): {main or '정보 없음'}")
    if garment == GarmentType.padding:
        lines.append(f"▶ 보온(용도 적합성) 판정 기준(충전재): {fibers_of(('충전재',)) or '정보 없음'}")
    others = [p.part for p in tag.composition if not p.part.startswith(("겉감", "본체", "충전재"))]
    if others:
        lines.append(f"▶ {', '.join(others)}의 섬유는 참고만 하고 내구성·착용감의 근거로 쓰지 않는다.")
    lines.append("세탁 표시: " + (", ".join(c.instruction for c in tag.care) if tag.care else "없음"))
    if tag.warnings:
        lines.append("주의 문구: " + ", ".join(tag.warnings))
    return "\n".join(lines)


def judge_quality(tag: TagInfo, garment: GarmentType | None = None, model: str | None = None) -> dict:
    """반환: {available, garment_type, grades[], retrieval, meta}"""
    garment = garment or guess_garment(tag)
    fibers = all_fibers(tag)
    if not fibers:
        return {"available": False, "garment_type": garment.value, "reason": "택에 소재 정보가 없습니다.",
                "grades": [], "retrieval": None, "meta": None}

    docs, retrieval = retrieve(judged_fibers(tag) or fibers, garment.value)
    doc_text = "\n\n".join(f"[{d.id}] {d.title}\n{d.text}" for d in docs)
    contents = [f"[옷 정보]\n{_describe(tag, garment)}\n\n[기준 문서]\n{doc_text}\n\n위 옷의 네 항목을 판정해."]
    judgment, meta = generate_structured("quality_judge", SYSTEM_PROMPT, contents, QualityJudgment, model=model)

    # 후처리: 항목 누락·중복 정리, 검색되지 않은 문서 id 제거(근거 위조 방지)
    valid_ids = {d.id for d in docs}
    # 내구성·착용감은 겉감 섬유 문서(또는 옷 종류·일반 규칙 문서)만 근거로 인정한다.
    main = set(main_fibers(tag))
    chunk_fibers = {c.id: c.fibers for c in load_chunks()}
    main_ok = {i for i in valid_ids if not chunk_fibers.get(i) or _fiber_hit(chunk_fibers[i], main)}
    by_crit: dict[Criterion, CriterionGrade] = {}
    for g in judgment.grades:
        if g.criterion not in by_crit:
            allowed = main_ok if g.criterion in (Criterion.durability, Criterion.comfort) else valid_ids
            g.evidence = [e for e in g.evidence if e in allowed]
            if g.grade != Grade.unknown and not g.evidence:
                g.grade = Grade.unknown  # 근거 없는 판정은 쓰지 않는다
            by_crit[g.criterion] = g
    grades = [
        by_crit.get(c) or CriterionGrade(criterion=c, grade=Grade.unknown, reason="판단할 근거가 없습니다.")
        for c in Criterion
    ]
    return {
        "available": any(g.grade != Grade.unknown for g in grades),
        "garment_type": garment.value,
        "grades": [{**g.model_dump(mode="json"), "label": CRITERION_KO[g.criterion]} for g in grades],
        "retrieval": retrieval,
        "meta": meta,
    }
