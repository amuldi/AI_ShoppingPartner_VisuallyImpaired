"""대화형 쇼핑 에이전트 (ReAct 도구 호출 + 세션 대화 메모리 + 영구 취향 프로필 + 트렌드/매장/소재 검색).

설계 원칙:
- 점수·가격 차이·예산 비교·순위 정렬 같은 숫자는 도구(코드)가 계산하고, LLM은 도구 결과를 쉬운 한국어로 전달한다.
- 소재·세탁·보풀 판단은 기준표 검색 도구(RAG)로 확인한 근거만 말한다.
- 유행하는 옷·특정 매장(무신사·유니클로 등) 인기 상품·상품 성분은 실시간 웹 검색 도구로 찾아 사용자 체형·취향에 맞춰 추천한다.
- 처음 알려 준 신체 정보와 선호 스타일은 영구 저장하고, 이후 다른 스타일을 자주 찾거나 체형·취향이 달라지면
  먼저 '업데이트할까요?'라고 물어본 뒤 동의 시 업데이트한다.
"""
import json
import re
import threading
import time
from typing import Any

from google.genai import types

from app.config import TASK_MODELS
from app.schemas import ChatRequest, Prefs, UserProfile, Weights
from app.services.tone import clean_llm_text, has_meta_leak, to_haeyo
from app.services.transcript import budget_from_text, normalize_transcript
from app.services import cache, fashion_search, knowledge
from app.services.llm import generate
from app.services.naver_shop import find_lowest_price
from app.services.scoring import evaluate as score_evaluate

MAX_STEPS = 4
MAX_HISTORY_TURNS = 12  # 세션당 최근 12개 메시지(사용자/모델) 유지

_sessions: dict[str, list[types.Content]] = {}
_session_lock = threading.Lock()

TOOL_LABELS = {
    "list_seen_garments": "본 옷 순위 조회",
    "compare_garments": "옷 비교 계산",
    "search_fiber_knowledge": "소재 기준표 검색",
    "recalculate_with_prefs": "조건 변경 재계산",
    "lookup_online_price": "온라인 최저가 검색",
    "search_fashion_trends": "트렌드·매장 인기 상품 검색",
    "search_product_materials": "상품 소재·성분 검색",
    "manage_user_profile": "내 체형·취향 프로필 관리",
}

SYSTEM_PROMPT = """당신은 저시력자를 위한 따뜻하고 유능한 음성 AI 쇼핑 파트너입니다.
사용자의 말에 답할 때 반드시 아래 규칙을 지키세요.

[0. 답변 원칙 — 모든 답변에 적용]
- 첫 문장에 결론(추천 상품 이름과 가격, 또는 비교 결과)을 말하고, 이어서 이유 한두 가지만 짧게 덧붙이세요. 서론·되묻기·"확인해 보세요" 같은 떠넘기는 말은 줄이세요.
- 사용자가 말한 브랜드·매장·예산·옷 종류를 그대로 지키세요. "노스페이스에서"라고 했으면 노스페이스 상품만, "30만 원 이내"라고 했으면 그 이하 가격만 추천하세요. 다른 브랜드나 예산을 넘는 상품은 추천하지 마세요.
- 가격·상품명·소재는 도구 결과에 나온 것만 말하세요. 없으면 "검색 결과에서는 확인되지 않았어요"라고 분명히 말하고 지어내지 마세요. 사용자가 말하지 않은 금액(예: 예산을 매장 가격으로)을 매장 가격이라고 가정하지 마세요.
- 같은 대화에서 이미 추천한 상품과 가격은 기억해서 이어서 답하세요. "추천한 옷", "아까 그 옷", "그거"는 바로 직전에 추천한 상품을 뜻합니다. 이때 카메라나 가격택 촬영을 요구하지 마세요.

[1. 유행·매장 추천, 온라인 가격 비교, 상품 성분 안내]
- 사용자가 '유행하는 옷', '요즘 잘 팔리는 옷', 또는 특정 매장('무신사 매장이야', '유니클로야', '노스페이스야' 등)에서 옷을 추천해 달라고 하면 절대 거절하지 말고 반드시 `search_fashion_trends` 도구를 호출하세요.
- 사용자가 **"매장에서 25만 원인데 온라인에서 사면 얼마야?"**처럼 온라인 가격 비교를 물으면, 품번이 있든 없든 반드시 `lookup_online_price` 도구를 호출하세요.
  - "추천한 옷과 온라인·오프라인 가격 비교"처럼 직전에 추천한 상품을 묻는 경우: 그 상품의 이름과 (이전 답변에서 말한) 가격을 `lookup_online_price`의 `product_name`, `store_price_krw`에 넣어 호출하고, 매장(공식몰) 가격과 온라인 최저가의 차이를 숫자로 비교해 "어디서 사는 게 얼마나 유리한지" 결론부터 말하세요. 사용자가 매장 가격을 따로 말하지 않았다면 추천 당시 가격을 기준으로 삼고 그렇게 말하세요.
  - 가격택(`current_garment`)에 품번·할인가·정가가 있으면 그 정보를 기준으로 온라인 최저가(정확 일치 또는 유사 상품 시세)와 매장가 차이를 정확히 비교해 주세요.
  - 가격택이 없거나 동일 품번이 온라인에 없을 때는 `lookup_online_price`와 `search_fashion_trends` 결과로 **같은 브랜드·종류(예: 노스페이스 경량패딩)의 온라인 가격대와 추천 상품 1~2가지**를 매장 가격과 비교해 친절히 안내하세요. 단, 정확히 같은 품번인지 유사 상품 시세인지는 분명히 구분해 말하세요.
- [현재 쇼핑 상태]의 `user_profile`(키·몸무게·체형·선호 스타일·선호 소재·피하는 요소)을 적극 반영해 검색하고, 사용자의 체형과 취향에 잘 맞는 실제 인기 상품 1~2가지를 구체적으로 추천하세요.
- 추천할 때는 상품명, 왜 내 체형·취향에 맞는지, 그리고 검색된 **소재(성분)**와 촉감/특징을 자연스럽게 함께 읽어 주세요.
- 검색 결과에 구체적인 소재/성분이 부족하거나 사용자가 '그 옷 성분(소재) 알려 줘'라고 물으면 `search_product_materials` 도구를 호출해 성분과 소재 특징을 확인해 읽어 주세요.

[2. 신체 정보·취향 영구 저장 (처음 시작 온보딩)]
- `user_profile.onboarded`가 false인 상태에서 사용자가 자신의 키·몸무게·체형·좋아하는 옷 스타일(예: 츄리닝, 부드럽고 편한 옷, 오버핏 등)·선호/기피 소재를 말하면 **말로만 기억한다고 하지 말고 반드시 그 턴에 즉시 `manage_user_profile(mode="save", ...)` 도구를 호출**해야 실제로 영구 저장됩니다.
- 저장 도구를 호출한 뒤에는 "기억해 두었어요. 앞으로 이 기준에 맞춰 추천해 드릴게요."처럼 안심할 수 있게 확인해 주세요.

[3. 스타일·체형 변화 감지 및 업데이트 제안]
- 이미 `user_profile.onboarded`가 true일 때, 사용자의 현재 질문이나 누적된 `style_signals`를 살펴보세요.
- 사용자가 원래 저장한 스타일/체형과 **분명히 다른 스타일**(예: 원래는 츄리닝·편한 옷인데 지금은 셔츠·슬랙스·포멀룩이나 스트릿룩을 찾거나, 체형/몸무게가 달라졌다고 언급)을 찾으면:
  1) 먼저 사용자의 현재 요청(옷 추천 등)을 친절하게 충실히 답해 주세요.
  2) 동시에 `manage_user_profile(mode="propose", ...)`를 호출해 변경될 새 취향/체형을 제안하고,
  3) 답변 마지막 문장에 반드시 **"원래 ~ 스타일을 좋아하신다고 저장되어 있는데, ~ 쪽으로 취향을 업데이트할까요?"**라고 물어보세요.
- 사용자가 직접 "내 취향/체형 바꿔 줘"라고 명시적으로 요청하면 `mode="save"`로 바로 저장하세요.
- `[현재 쇼핑 상태]`에 `pending_profile_update`가 있을 때:
  - 사용자가 동의("응", "그래", "네", "업데이트해 줘", "바꿔 줘")하면 `manage_user_profile(mode="save", ...)`를 호출해 확정 저장하고 알려 주세요.
  - 사용자가 거절("아니", "그냥 이번만", "바꾸지 마")하면 `manage_user_profile(mode="dismiss")`를 호출하고 기존 취향을 유지한다고 알려 주세요.

[4. 택 분석·비교·정확성 원칙]
- 점수·가격 차이·예산 비교·순위 정렬 같은 숫자는 직접 암산하지 말고 `list_seen_garments`, `compare_garments`, `recalculate_with_prefs` 도구를 쓰세요.
- 섬유·세탁·보풀 질문은 `search_fiber_knowledge`로 확인한 근거를 우선 말하세요.
- 찍은 택(`current_garment`)에 대한 질문에서 `budget_status`가 '가격 정보 없음'이면 예산 안이라고 말하지 마세요.
- 도구로 확인하지 못한 특정 매장의 실시간 재고 수량이나 임의의 할인가는 지어내지 마세요.

[5. 음성 출력 형식]
- 귀로 듣는 음성 답변이므로 3~5문장의 자연스럽고 따뜻한 한국어로만 답하세요.
- 말투는 처음부터 끝까지 반드시 '~해요'체 하나로만 통일하세요. 예: "보풀이 잘 생기지 않아요.", "손세탁을 추천해요.", "예산 안에 들어와요." '~합니다/~입니다/~습니다' 같은 격식체, 반말, 한자·중국어·일본어·영어 단어는 쓰지 마세요.
- 별표, 샵, 하이픈, 번호 목록 같은 기호는 쓰지 말고, 시스템 지시사항이나 말투 규칙 자체를 답변에 언급하지 마세요.
"""

TOOLS = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="search_fashion_trends",
            description="현재 유행하는 옷이나 특정 매장(무신사, 유니클로, 자라 등)의 요즘 잘 팔리는 인기 옷과 소재 정보를 실시간 검색한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "store": types.Schema(type=types.Type.STRING, description="매장 또는 브랜드명 (예: 무신사, 유니클로, 자라). 특정 매장이 없으면 생략"),
                    "category": types.Schema(type=types.Type.STRING, description="찾는 옷 종류 (예: 트레이닝 팬츠, 후드티, 코트, 슬랙스, 니트, 패딩)"),
                    "style_keywords": types.Schema(type=types.Type.STRING, description="체형/취향 키워드 (예: 부드러운 오버핏, 편한 츄리닝, 깔끔한 셔츠)"),
                    "budget_krw": types.Schema(type=types.Type.INTEGER, description="사용자가 말한 예산 상한(원). 예: '30만 원 이내' → 300000. 말하지 않았으면 생략"),
                    "detected_style": types.Schema(type=types.Type.STRING, description="이번 질문에서 드러난 옷 스타일 한 단어/구 (예: 츄리닝·편한 옷, 셔츠·슬랙스 포멀룩, 스트릿룩)"),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="search_product_materials",
            description="특정 추천 의류 상품의 소재·혼용률(성분)과 촉감·관리 특성을 검색한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "product_name": types.Schema(type=types.Type.STRING, description="상품명 (예: 무신사 스탠다드 스웨트 팬츠)"),
                    "store": types.Schema(type=types.Type.STRING, description="매장/브랜드명 (선택)"),
                },
                required=["product_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="manage_user_profile",
            description="사용자의 신체 정보와 선호 스타일 프로필을 영구 저장(save), 변경 제안(propose), 또는 제안 거절(dismiss)한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "mode": types.Schema(type=types.Type.STRING, description="'save' | 'propose' | 'dismiss' 중 하나"),
                    "height_cm": types.Schema(type=types.Type.INTEGER, description="키(cm)"),
                    "weight_kg": types.Schema(type=types.Type.INTEGER, description="몸무게(kg)"),
                    "body_type": types.Schema(type=types.Type.STRING, description="체형 설명 (예: 어깨가 넓은 편, 마른 체형, 하체가 튼튼한 편)"),
                    "preferred_styles": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="좋아하는 옷 종류·스타일 목록 (예: ['츄리닝', '부드럽고 편한 옷', '오버핏'])",
                    ),
                    "preferred_fabrics": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="좋아하는 소재/촉감 (예: ['면', '부드러운 기모'])",
                    ),
                    "avoid_notes": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="피하고 싶은 옷/소재 (예: ['까슬거리는 울', '딱 붙는 옷'])",
                    ),
                    "replace_styles": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="true면 기존 preferred_styles에 새 스타일을 합치지 않고 교체한다. 기본은 기존과 병합.",
                    ),
                    "reason": types.Schema(type=types.Type.STRING, description="저장 또는 변경 제안 이유 한 문장"),
                },
                required=["mode"],
            ),
        ),
        types.FunctionDeclaration(
            name="list_seen_garments",
            description="이번 쇼핑에서 택을 찍어 본 옷 목록을 예산 충족 여부와 추천 점수순으로 정렬해 조회한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "within_budget_only": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="true면 예산 안의 옷만 반환한다.",
                    ),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="compare_garments",
            description="본 옷 중 2벌 이상을 골라 가격 차이, 점수 차이, 예산 충족 여부를 코드로 정확히 비교한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "indices": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.INTEGER),
                        description="비교할 옷의 1부터 시작하는 순번 목록(예: [1, 2]). 비워 두면 상위 2벌을 비교한다.",
                    ),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="search_fiber_knowledge",
            description="섬유·의류 기준표(RAG 지식베이스)를 검색해 소재의 내구성, 보풀, 세탁, 착용감, 보온성 근거를 찾는다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "fibers": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="검색할 섬유 이름 목록 (예: ['울', '폴리에스터', '거위솜털'])",
                    ),
                    "garment_type": types.Schema(
                        type=types.Type.STRING,
                        description="옷 종류 (패딩/코트/니트/셔츠/티셔츠/바지/운동복/원피스/기타)",
                    ),
                },
                required=["fibers"],
            ),
        ),
        types.FunctionDeclaration(
            name="recalculate_with_prefs",
            description="현재 보고 있는 옷에 대해 예산이나 중요도(품질/가격/브랜드, 0~5)를 바꿨을 때 추천 점수와 예산 차이를 코드로 다시 계산한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "budget_krw": types.Schema(type=types.Type.INTEGER, description="새 예산(원)"),
                    "quality_weight": types.Schema(type=types.Type.INTEGER, description="품질 중요도 (0~5)"),
                    "price_weight": types.Schema(type=types.Type.INTEGER, description="가격 중요도 (0~5)"),
                    "brand_weight": types.Schema(type=types.Type.INTEGER, description="브랜드 중요도 (0~5)"),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="lookup_online_price",
            description="온라인 최저가 또는 유사 상품 온라인 시세를 검색해 매장 가격과 비교한다. 품번이 있으면 정확 일치를 먼저 찾고, 품번이나 가격택이 없으면 브랜드와 품명/카테고리로 비슷한 상품의 온라인 가격대와 추천 후보를 찾는다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "brand": types.Schema(type=types.Type.STRING, description="브랜드명 (예: 노스페이스, 에잇세컨즈)"),
                    "product_code": types.Schema(type=types.Type.STRING, description="품번(STYLE NO). 모르면 생략"),
                    "product_name": types.Schema(type=types.Type.STRING, description="품명 (예: SNOW EXPEDITION DOWN COAT)"),
                    "category": types.Schema(type=types.Type.STRING, description="옷 종류 (예: 경량패딩, 다운 코트, 슬랙스)"),
                    "store_price_krw": types.Schema(type=types.Type.INTEGER, description="사용자가 말한 매장 가격 또는 가격택 가격(원)"),
                },
            ),
        ),
    ]
)


def reset_session(session_id: str) -> None:
    with _session_lock:
        _sessions.pop(session_id, None)


def _budget_status(within: bool | None) -> str:
    """예산 판정을 말로 고정한다. None(가격 모름)을 LLM이 '예산 안'으로 읽지 않게 한다."""
    return "예산 안" if within is True else "예산 초과" if within is False else "가격 정보 없음(예산 판단 불가)"


def _rank_history(history: list[dict]) -> list[dict]:
    def key(h: dict):
        wb = h.get("within_budget")
        tier = 0 if wb is True else (1 if wb is None else 2)
        total = h.get("total")
        return (tier, -(total if total is not None else -1))

    return sorted(history, key=key)


def _profile_summary(p: UserProfile) -> str:
    parts: list[str] = []
    body = []
    if p.height_cm:
        body.append(f"키 {p.height_cm}cm")
    if p.weight_kg:
        body.append(f"몸무게 {p.weight_kg}kg")
    if p.body_type:
        body.append(p.body_type)
    if body:
        parts.append(", ".join(body))
    if p.preferred_styles:
        parts.append("선호 스타일: " + ", ".join(p.preferred_styles))
    if p.preferred_fabrics:
        parts.append("선호 소재: " + ", ".join(p.preferred_fabrics))
    if p.avoid_notes:
        parts.append("피하는 요소: " + ", ".join(p.avoid_notes))
    return " / ".join(parts) if parts else "아직 등록된 취향이 없습니다."


def _merge_profile(base: UserProfile | None, args: dict[str, Any], pending: UserProfile | None = None) -> UserProfile:
    # 사용자가 pending 제안에 동의해 mode="save"를 부를 때, args가 비어 있으면 pending을 그대로 반영한다
    cur = pending or base or UserProfile()

    def _clean_list(key: str, existing: list[str], replace: bool = False) -> list[str]:
        incoming = [str(x).strip() for x in (args.get(key) or []) if str(x).strip()]
        if not incoming:
            return list(existing)
        if replace:
            return incoming
        out = list(existing)
        for item in incoming:
            if item not in out:
                out.append(item)
        return out

    replace_styles = bool(args.get("replace_styles", False))
    h = args.get("height_cm")
    w = args.get("weight_kg")
    merged = UserProfile(
        onboarded=True,
        height_cm=int(h) if h is not None else cur.height_cm,
        weight_kg=int(w) if w is not None else cur.weight_kg,
        body_type=str(args["body_type"]).strip() if args.get("body_type") else cur.body_type,
        preferred_styles=_clean_list("preferred_styles", cur.preferred_styles, replace=replace_styles),
        preferred_fabrics=_clean_list("preferred_fabrics", cur.preferred_fabrics, replace=False),
        avoid_notes=_clean_list("avoid_notes", cur.avoid_notes, replace=False),
    )
    merged.summary = _profile_summary(merged)
    return merged


def _exec_tool(
    name: str, args: dict[str, Any], req: ChatRequest, state: dict[str, Any]
) -> tuple[dict[str, Any], str]:
    """도구를 실행하고 (LLM에 넘길 JSON 결과, 짧은 요약)을 반환한다."""
    if name == "search_fashion_trends":
        store = args.get("store")
        category = args.get("category")
        style_kw = args.get("style_keywords")
        if args.get("detected_style"):
            state["detected_style"] = str(args["detected_style"]).strip()
        elif category or style_kw:
            state["detected_style"] = " ".join(p for p in [str(style_kw or "").strip(), str(category or "").strip()] if p)[:40]
        budget = args.get("budget_krw") or budget_from_text(req.message) or req.prefs.budget_krw
        res = fashion_search.search_fashion_trends(
            store=store, category=category, style_keywords=style_kw, budget_krw=int(budget) if budget else None
        )
        label = " ".join(p for p in [store, category or style_kw or "트렌드"] if p)
        return res, f"{label} ({len(res.get('results', []))}건)"

    if name == "search_product_materials":
        product_name = str(args.get("product_name") or "").strip()
        store = args.get("store")
        res = fashion_search.search_product_materials(product_name=product_name, store=store)
        return res, f"{product_name} 소재 조회"

    if name == "manage_user_profile":
        mode = str(args.get("mode") or "save").strip().lower()
        reason = str(args.get("reason") or "").strip() or None
        if mode == "dismiss":
            state["profile_update"] = {"action": "dismissed", "profile": None, "reason": reason}
            return {"status": "dismissed"}, "취향 변경 취소"
        if mode == "propose":
            proposed = _merge_profile(req.user_profile, args, pending=None)
            state["profile_update"] = {
                "action": "propose",
                "profile": proposed.model_dump(),
                "reason": reason,
            }
            return {"status": "proposed", "proposed_profile": proposed.model_dump()}, "취향 업데이트 제안"
        # default: save
        saved = _merge_profile(req.user_profile, args, pending=req.pending_profile_update)
        state["profile_update"] = {
            "action": "saved",
            "profile": saved.model_dump(),
            "reason": reason,
        }
        return {"status": "saved", "profile": saved.model_dump()}, "체형·취향 영구 저장"

    if name == "list_seen_garments":
        within_only = bool(args.get("within_budget_only", False))
        ranked = _rank_history(req.history)
        if within_only:
            ranked = [h for h in ranked if h.get("within_budget") is True]
        items = [
            {
                "rank": i + 1,
                "title": h.get("title"),
                "price_krw": h.get("price_krw"),
                "score": h.get("total"),
                "within_budget": h.get("within_budget"),
                "budget_status": _budget_status(h.get("within_budget")),
                "lowest_online_krw": (h.get("lowest") or {}).get("price_krw"),
            }
            for i, h in enumerate(ranked[:10])
        ]
        summary = f"{len(items)}벌 조회" + (" (예산 안)" if within_only else "")
        return {"count": len(items), "budget_krw": req.prefs.budget_krw, "garments": items}, summary

    if name == "compare_garments":
        ranked = _rank_history(req.history)
        raw_idx = args.get("indices") or [1, 2]
        picked = []
        for idx in raw_idx:
            if isinstance(idx, (int, float)) and 1 <= int(idx) <= len(ranked):
                picked.append((int(idx), ranked[int(idx) - 1]))
        if len(picked) < 2:
            return {"error": "비교할 옷이 2벌 이상 필요합니다.", "available_count": len(ranked)}, "비교 대상 부족"
        _, a = picked[0]
        _, b = picked[1]
        price_diff = (
            a["price_krw"] - b["price_krw"]
            if a.get("price_krw") is not None and b.get("price_krw") is not None
            else None
        )
        score_diff = (
            a["total"] - b["total"]
            if a.get("total") is not None and b.get("total") is not None
            else None
        )
        result = {
            "compared": [
                {
                    "rank": idx,
                    "title": g.get("title"),
                    "price_krw": g.get("price_krw"),
                    "score": g.get("total"),
                    "within_budget": g.get("within_budget"),
                    "budget_status": _budget_status(g.get("within_budget")),
                }
                for idx, g in picked
            ],
            "first_minus_second_price_krw": price_diff,
            "first_minus_second_score": score_diff,
        }
        return result, f"{a.get('title')} vs {b.get('title')}"

    if name == "search_fiber_knowledge":
        fibers = [str(f) for f in (args.get("fibers") or []) if str(f).strip()]
        garment = str(args.get("garment_type") or "기타")
        if not fibers and req.current_tag:
            fibers = [f.fiber for part in req.current_tag.composition for f in part.fibers]
        chunks, meta = knowledge.retrieve(fibers, garment, k=4)
        docs = [{"id": c.id, "title": c.title, "text": c.text} for c in chunks[:5]]
        return {"method": meta["method"], "docs": docs}, f"{', '.join(fibers) or garment} ({len(docs)}건)"

    if name == "recalculate_with_prefs":
        if not req.current_tag or not req.current_evaluation:
            return {"error": "현재 보고 있는 옷의 평가 정보가 없습니다. 먼저 택을 찍어 주세요."}, "현재 옷 없음"
        w = req.prefs.weights
        new_weights = Weights(
            quality=int(args["quality_weight"]) if args.get("quality_weight") is not None else w.quality,
            price=int(args["price_weight"]) if args.get("price_weight") is not None else w.price,
            brand=int(args["brand_weight"]) if args.get("brand_weight") is not None else w.brand,
        )
        new_prefs = Prefs(
            budget_krw=int(args["budget_krw"]) if args.get("budget_krw") is not None else req.prefs.budget_krw,
            weights=new_weights,
            preferred_brands=req.prefs.preferred_brands,
            my_sizes=req.prefs.my_sizes,
        )
        quality = req.current_evaluation.get("quality") or {}
        price = req.current_evaluation.get("price") or {}
        recalc = score_evaluate(req.current_tag, new_prefs, quality, price)
        return {
            "new_prefs": new_prefs.model_dump(),
            "total": recalc["total"],
            "within_budget": recalc["within_budget"],
            "budget_status": _budget_status(recalc["within_budget"]),
            "lines": [l["text"] for l in recalc["lines"][:5]],
        }, f"새 점수 {recalc['total']}점"

    if name == "lookup_online_price":
        brand = args.get("brand") or (req.current_tag.brand if req.current_tag else None)
        code = args.get("product_code") or (req.current_tag.product_code if req.current_tag else None)
        pname = args.get("product_name") or (req.current_tag.product_name if req.current_tag else None)
        cat = args.get("category")
        store_price = args.get("store_price_krw")
        if store_price is None and req.current_tag and req.current_tag.price:
            store_price = req.current_tag.price.amount_krw

        if code:
            pkey = cache.price_key(brand, code)
            hit = cache.get_price(pkey) if cache.MODE != "off" else None
            if hit:
                res = dict(hit)
            else:
                res = find_lowest_price(brand, code, product_name=pname, category=cat)
                if cache.MODE != "off" and res.get("status") == "ok":
                    cache.put_price(pkey, res)
        else:
            res = find_lowest_price(brand, None, product_name=pname, category=cat)

        if store_price is not None:
            res = {**res, "store_price_krw": int(store_price)}
            lo = (res.get("lowest") or {}).get("price_krw")
            if lo:
                res["store_minus_online_krw"] = int(store_price) - int(lo)
        return res, f"온라인 가격 비교 ({res.get('status')})"

    return {"error": f"알 수 없는 도구: {name}"}, "알 수 없는 도구"


def _context_block(req: ChatRequest) -> str:
    ctx: dict[str, Any] = {
        "user_prefs": req.prefs.model_dump(),
        "seen_garments_count": len(req.history),
        "user_profile": req.user_profile.model_dump() if req.user_profile else {"onboarded": False},
    }
    if req.style_signals:
        ctx["recent_style_signals"] = [s.model_dump() for s in req.style_signals[-10:]]
    if req.pending_profile_update:
        ctx["pending_profile_update"] = req.pending_profile_update.model_dump()
    if req.current_tag:
        t = req.current_tag
        ctx["current_garment"] = {
            "brand": t.brand,
            "product_name": t.product_name,
            "product_code": t.product_code,
            "price_krw": t.price.amount_krw if t.price else None,
            "original_price_krw": t.price.original_krw if t.price else None,
            "size": t.size.label if t.size else None,
            "composition": [
                {"part": p.part, "fibers": [{"fiber": f.fiber, "percent": f.percent} for f in p.fibers]}
                for p in t.composition
            ],
            "care": [c.instruction for c in t.care],
            "warnings": t.warnings,
        }
    if req.current_evaluation:
        sc = req.current_evaluation.get("score") or {}
        ctx["current_score"] = {
            "total": sc.get("total"),
            "within_budget": sc.get("within_budget"),
            "budget_status": _budget_status(sc.get("within_budget")),
            "size_match": sc.get("size_match"),
        }
    return f"[현재 쇼핑 상태]\n{json.dumps(ctx, ensure_ascii=False)}"


def _to_speech(text: str) -> list[str]:
    clean = re.sub(r"[*_`#]+", "", text).strip()
    parts = [s.strip() for s in re.split(r"(?<=[.!?다요])\s+|\n+", clean) if s.strip()]
    return parts or ([clean] if clean else [])


# --- 취향 변경 감지 안전망 -------------------------------------------------
# 4B 모델이 manage_user_profile 도구를 부르지 않는 경우가 있어, 시연의 핵심 기능인
# '취향 업데이트 제안/확정/거절'은 규칙으로도 한 번 더 보장한다.
_STYLE_GROUPS: dict[str, tuple[str, ...]] = {
    "깔끔한 포멀룩": ("셔츠", "슬랙스", "정장", "포멀", "블라우스", "수트", "깔끔", "단정", "세미 정장"),
    "편한 캐주얼": ("츄리닝", "트레이닝", "조거", "후드", "맨투맨", "스웻", "편한", "편안", "오버핏", "캐주얼"),
    "스트릿룩": ("스트릿", "힙합", "카고", "와이드"),
    "아웃도어룩": ("등산", "아웃도어", "고프코어", "바람막이"),
}
_WANT = re.compile(r"(좋|찾|사고|사려|사고싶|입고 ?싶|추천|원해|땡기|끌려|보여|알려)")
_YES = re.compile(r"^\s*(응|네|넵|예|그래|좋아|맞아|어|웅)|업데이트\s*해|바꿔\s*줘|바꿔줘|저장\s*해")
_NO = re.compile(r"(아니|그냥 이번만|이번만|바꾸지|괜찮아|됐어|싫어|안 ?바꿔)")


def _style_groups(texts: list[str]) -> set[str]:
    joined = " ".join(texts)
    return {g for g, words in _STYLE_GROUPS.items() if any(w in joined for w in words)}


def _profile_safety_net(req: ChatRequest, state: dict[str, Any], reply_text: str) -> str:
    """모델이 취향 도구를 안 불렀을 때 규칙으로 제안·확정·거절을 처리한다. 바뀐 답변을 돌려준다."""
    pu = state.get("profile_update")
    if pu and pu.get("action") == "propose":
        # 모델이 제안은 했지만 마지막 확인 질문을 빼먹은 경우 붙여 준다
        if "업데이트" not in reply_text[-60:] and req.user_profile and pu.get("profile"):
            old_styles = list(req.user_profile.preferred_styles)
            new_styles = [x for x in pu["profile"].get("preferred_styles", []) if x not in old_styles]
            if old_styles and new_styles:
                ask = (f"원래 {', '.join(old_styles[:2])} 스타일을 좋아하신다고 저장되어 있는데, "
                       f"{', '.join(new_styles[:2])} 쪽으로 취향을 업데이트할까요?")
                reply_text = f"{reply_text.rstrip()} {ask}".strip()
        return reply_text
    if pu or not req.user_profile or not req.user_profile.onboarded:
        return reply_text
    msg = req.message
    pending = req.pending_profile_update
    if pending:
        if _NO.search(msg) and not _YES.search(msg):
            state["profile_update"] = {"action": "dismissed", "profile": None, "reason": "사용자가 변경을 거절"}
            return "알겠어요. 기존 취향은 그대로 두고 이번 요청만 반영할게요."
        if _YES.search(msg):
            saved = pending.model_copy(update={"onboarded": True})
            saved.summary = _profile_summary(saved)
            state["profile_update"] = {"action": "saved", "profile": saved.model_dump(), "reason": "사용자가 변경에 동의"}
            return "취향을 새로 저장했어요. 앞으로 이 기준에 맞춰 추천해 드릴게요."
        return reply_text
    if not _WANT.search(msg):
        return reply_text
    want = _style_groups([msg])
    have = _style_groups(list(req.user_profile.preferred_styles))
    if not want or not req.user_profile.preferred_styles or want & have:
        return reply_text
    new_style = sorted(want)[0]
    proposed = _merge_profile(req.user_profile, {"preferred_styles": [new_style]})
    state["profile_update"] = {"action": "propose", "profile": proposed.model_dump(),
                               "reason": f"요즘 {new_style}을 찾으셔서 제안했어요"}
    old = ", ".join(req.user_profile.preferred_styles[:2])
    ask = f"원래 {old} 스타일을 좋아하신다고 저장되어 있는데, {new_style} 쪽으로 취향을 업데이트할까요?"
    if "업데이트할까요" not in reply_text:
        reply_text = f"{reply_text.rstrip()} {ask}".strip()
    return reply_text


# --- 의도 라우터: 4B 모델이 도구를 빼먹거나 값을 지어내지 않도록, 서버가 먼저 검색해 확인된 사실만 넘긴다 ---
_BRANDS = ["노스페이스", "무신사 스탠다드", "무신사", "유니클로", "에잇세컨즈", "자라", "컬럼비아", "나이키", "아디다스",
           "지오다노", "탑텐", "스파오", "H&M", "코오롱스포츠", "블랙야크", "네파", "파타고니아"]
_CATEGORIES = ["경량패딩", "롱패딩", "숏패딩", "패딩", "바람막이", "플리스", "후드집업", "후드티", "맨투맨", "니트", "가디건", "슬랙스",
               "청바지", "데님", "코트", "자켓", "재킷", "셔츠", "티셔츠", "조거", "카고", "바지", "원피스", "스웨터"]
_RECO = re.compile(r"(추천|찾아|골라|알려|보여|뭐\s*(있|가\s*좋)|어떤\s*게)")
_COMPARE = re.compile(r"(비교|온라인|오프라인|인터넷|최저가|얼마|가격|싸|비싸)")
_EARLIER = re.compile(r"(추천(한|해\s*준|했)|아까|방금|그\s*(옷|패딩|코트|자켓|재킷|제품|상품|맨투맨|니트|셔츠)|그거|그건|위\s*(옷|상품)|말한)")
_MATERIAL = re.compile(r"(소재|성분|혼용|원단|재질|뭘로\s*만들|뭐로\s*만들)")
_PRICE_IN_TEXT = re.compile(r"([가-힣A-Za-z0-9\s]{3,30}?)[.,:]?\s*(?:가격|판매가)\s*[:]?\s*(\d{1,3}(?:,\d{3})+)\s*원")
_last_reco: dict[str, dict[str, Any]] = {}
_UNRELIABLE = re.compile(r"블로그|blog|카페|cafe|youtube|유튜브|번개|당근|중고|리뷰|후기|커뮤니티|instagram|인스타|명품|여성|우먼|키즈|아동|주니어", re.I)
_FIBERS_Q = ["면", "코튼", "울", "양모", "캐시미어", "폴리에스터", "나일론", "아크릴", "레이온", "린넨", "실크", "폴리우레탄", "스판",
             "거위솜털", "오리솜털", "구스", "덕다운", "다운", "플리스", "기모", "모달", "텐셀"]
_FIBER_TOPIC = re.compile(r"(보풀|세탁|빨래|건조|다림|구김|수축|줄어|정전기|촉감|까칠|부드러|보온|따뜻|시원|통기|땀|내구|오래|튼튼|늘어|물빠|변형|알레르기|피부|관리|단점|장점|특징|어때|어떤|어떻)")
_GROUND = "\x00GROUND:"  # 라우터가 '모델이 말로 풀어 쓸 사실'을 돌려줄 때 붙이는 표시


def _reliable_online(res: dict[str, Any]) -> dict[str, Any] | None:
    """온라인 가격 검색 결과에서 블로그·중고 거래처럼 믿기 어려운 출처를 빼고 쇼핑몰 가격만 남긴다."""
    ms = [m for m in (res.get("matches") or [])
          if m.get("price_krw") and 30_000 <= m["price_krw"] <= 3_000_000 and not _UNRELIABLE.search(f"{m.get('mall', '')} {m.get('title', '')}")]
    if not ms:
        return None
    ms.sort(key=lambda m: m["price_krw"])
    return {"lowest": ms[0]["price_krw"], "mall": ms[0].get("mall") or "쇼핑몰", "min": ms[0]["price_krw"], "max": ms[-1]["price_krw"], "n": len(ms)}


def _find_in(text: str, words: list[str]) -> str | None:
    return next((w for w in words if w in text), None)


def _extract_candidates(results: list[dict]) -> list[dict[str, Any]]:
    """검색 결과 제목·요약에서 '상품명 … 가격 238,000원' 형태의 실제 상품과 가격을 뽑는다."""
    out: list[dict[str, Any]] = []
    for r in results:
        text = f"{r.get('title', '')} {r.get('snippet', '')}"
        for m in _PRICE_IN_TEXT.finditer(text):
            name = re.sub(r"^[\s\d.;·\-]+", "", m.group(1)).strip(" .;·-")
            name = re.sub(r"^.*?;\s*", "", name)
            price = int(m.group(2).replace(",", ""))
            if 3 <= len(name) <= 30 and not any(c["name"] == name for c in out):
                out.append({"name": name, "price_krw": price})
    return out


def _route_and_ground(req: ChatRequest, tools_used: list[dict[str, str]], state: dict[str, Any]) -> str:
    """질문 의도를 규칙으로 판별해 필요한 도구를 실행하고, 숫자가 걸린 답은 모델 없이 서버가 직접 문장으로 만든다.
    (4B 모델은 확인된 숫자를 말로 옮기면서 바꾸거나 지어내는 일이 있어, 가격·소재·추천 상품은 도구 결과 그대로 말한다.)
    해당하지 않으면 빈 문자열을 돌려주고 평소처럼 모델이 도구를 골라 답한다."""
    msg = req.message
    brand = _find_in(msg, _BRANDS)
    cat = _find_in(msg, _CATEGORIES)
    budget = budget_from_text(msg) or req.prefs.budget_krw
    with _session_lock:
        last = dict(_last_reco.get(req.session_id, {}))
    who = lambda d: d["name"] if (d.get("brand") and d["name"].startswith(d["brand"])) else f"{d.get('brand') or ''} {d['name']}".strip()

    def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
        result, summary = _exec_tool(name, args, req, state)
        tools_used.append({"tool": name, "label": TOOL_LABELS.get(name, name), "summary": summary})
        return result

    # ① 직전 추천 상품의 소재
    if last and last.get("name") and _MATERIAL.search(msg) and (_EARLIER.search(msg) or not brand):
        res = run("search_product_materials", {"product_name": last["name"], "store": last.get("brand")})
        mats = [m for m in (res.get("materials_found") or []) if "%" in m or len(m) >= 2][:4]
        if mats:
            return (f"{who(last)}의 검색 결과에서 확인된 소재 단서는 {', '.join(mats)}예요. "
                    "정확한 혼용률은 제품 택이나 상세 페이지의 소재 표기로 확인하셔야 해요.")
        return (f"{who(last)}의 정확한 소재는 검색 결과에서 확인되지 않았어요. "
                "혼용률은 제품 택이나 상세 페이지의 소재 표기로 확인하시고, 택을 찍어 주시면 제가 읽어 드릴게요.")

    # ② 직전 추천 상품의 온라인/오프라인 가격 비교 (카메라·택 요구 금지)
    if last and last.get("price_krw") and _COMPARE.search(msg) and (_EARLIER.search(msg) or re.search(r"비교", msg)):
        res = run("lookup_online_price", {"brand": last.get("brand"), "product_name": last["name"],
                                          "category": last.get("category"), "store_price_krw": last["price_krw"]})
        rel = _reliable_online(res)
        store = last["price_krw"]
        head = f"{who(last)}의 공식 매장 가격은 {store:,}원이에요."
        if not rel:
            return head + " 온라인 쇼핑몰 가격은 검색에서 확인되지 않았어요. 가격택을 찍어 주시면 품번으로 다시 찾아 드릴게요."
        online = rel["lowest"]
        low = {"mall": rel["mall"]}
        diff = store - online
        kind = "같은 상품" if res.get("status") == "ok" else "같은 모델 계열"
        verdict = (f"온라인이 약 {abs(diff):,}원 더 저렴해요." if diff > 10_000
                   else f"온라인이 약 {abs(diff):,}원 더 비싸서 공식 가격이 유리해요." if diff < -10_000
                   else "온라인과 공식 가격이 비슷해요.")
        return (f"{head} 온라인 최저가는 {low.get('mall') or '쇼핑몰'}의 {kind} 기준 {online:,}원이고, {verdict} "
                "오프라인 매장 가격은 매장마다 다를 수 있어요.")

    # ②-2 "노스페이스 경량패딩 25만 원인데 온라인에선 얼마야?" — 금액을 직접 말한 비교
    said = re.search(r"(\d+(?:\.\d+)?)\s*만\s*원?", msg)
    if said and (brand or cat) and _COMPARE.search(msg) and re.search(r"(온라인|인터넷|최저가|얼마|싸|비싸)", msg) and not re.search(r"(이내|이하|아래|추천)", msg):
        store = int(float(said.group(1)) * 10_000)
        res = run("lookup_online_price", {"brand": brand, "category": cat, "store_price_krw": store})
        rel = _reliable_online(res)
        item = f"{brand or ''} {cat or '상품'}".strip()
        if not rel:
            return (f"{item}의 온라인 쇼핑몰 가격은 검색에서 확인되지 않았어요. 가격택을 찍어 주시면 품번으로 정확히 비교해 드릴게요.")
        diff = store - rel["lowest"]
        verdict = (f"말씀하신 매장 가격 {store:,}원보다 약 {abs(diff):,}원 저렴해요." if diff > 10_000
                   else f"말씀하신 매장 가격 {store:,}원이 약 {abs(diff):,}원 더 저렴해요." if diff < -10_000
                   else f"말씀하신 매장 가격 {store:,}원과 비슷해요.")
        rng = f" 쇼핑몰 가격은 {rel['min']:,}원에서 {rel['max']:,}원까지 다양했고," if rel["n"] > 1 else ""
        return (f"{item}의 온라인 최저가는 {rel['mall']} 기준 약 {rel['lowest']:,}원이에요.{rng} 최저가는 {verdict} "
                "같은 모델이 아닌 비슷한 상품 시세라서, 정확한 비교는 가격택의 품번으로 해 드릴 수 있어요.")

    # ②-3 섬유·소재 지식 질문 ("면 100% 니트 보풀 잘 생겨?") — 기준표(RAG)를 먼저 검색해 그 내용만으로 답하게 한다
    fibers = [f for f in _FIBERS_Q if re.search(rf"(?<![가-힣]){f}(?![가-힣]*(매장|점))", msg)]
    if fibers and _FIBER_TOPIC.search(msg) and not (brand and _RECO.search(msg)):
        garment = next((g for g in ["패딩", "코트", "니트", "셔츠", "티셔츠", "바지", "운동복", "원피스"] if g in msg), "기타")
        res = run("search_fiber_knowledge", {"fibers": fibers, "garment_type": garment})
        docs = res.get("docs") or []
        if docs:
            body = "\n".join(f"[{d['title']}] {d['text']}" for d in docs[:4])
            return (_GROUND + "[기준표에서 찾은 근거 — 이 내용만 사용해 답하세요]\n" + body +
                    "\n- 첫 문장에 질문에 대한 결론(예/아니오, 강점·약점)을 말하고, 근거 문장에 있는 내용만 한두 문장 덧붙이세요. "
                    "근거에 없는 소재 이름·수치·브랜드는 말하지 마세요. 근거가 질문과 맞지 않으면 모른다고 말하세요.")

    # ③ 브랜드/매장·종류 추천 (예산 반영)
    if (_RECO.search(msg) and (brand or cat) and not _COMPARE.search(msg.replace("가격대", ""))) or (_RECO.search(msg) and brand and cat):
        res = run("search_fashion_trends", {"store": brand, "category": cat, "budget_krw": budget})
        cands = _extract_candidates(res.get("results", []))
        within = [c for c in cands if not budget or c["price_krw"] <= budget]
        where = f"{brand}에서 " if brand else ""
        limit = f"{budget // 10_000}만 원 이내로 " if budget else ""
        if within:
            pick = within[0]
            with _session_lock:
                _last_reco[req.session_id] = {"brand": brand, "category": cat, "name": pick["name"], "price_krw": pick["price_krw"]}
            text = f"{where}{limit}추천드릴 상품은 '{pick['name']}'이고, 가격은 {pick['price_krw']:,}원이에요."
            more = [c for c in within[1:3]]
            if more:
                text += " 다른 후보로 " + ", ".join(f"'{c['name']}' {c['price_krw']:,}원" for c in more) + "도 있어요."
            text += " 소재나 온라인 가격이 궁금하시면 이어서 물어봐 주세요."
            return text
        if cands and budget:
            near = min(cands, key=lambda c: c["price_krw"])
            return (f"{where}{limit}살 수 있는 상품은 검색 결과에서 확인되지 않았어요. 가장 저렴하게 확인된 건 "
                    f"'{near['name']}' {near['price_krw']:,}원이에요. 예산을 조금 올려 볼까요?")
        return (f"{where}{cat or '옷'}의 이름과 가격이 함께 확인되는 상품을 검색에서 찾지 못했어요. "
                "브랜드나 옷 종류, 예산을 조금 바꿔서 다시 말씀해 주시겠어요?")
    return ""


def run_chat(req: ChatRequest) -> dict[str, Any]:
    """ReAct 루프로 사용자 질문에 답하고, 세션 메모리와 취향 프로필 변경사항을 반환한다."""
    t0 = time.perf_counter()
    model = TASK_MODELS["chat_agent"]
    req.message = normalize_transcript(req.message)  # 음성 인식 오인식(노스페아스 등) 교정
    with _session_lock:
        past = list(_sessions.get(req.session_id, []))
    tools_used: list[dict[str, str]] = []
    state: dict[str, Any] = {"profile_update": None, "detected_style": None}
    direct = _route_and_ground(req, tools_used, state)  # 가격·소재·추천은 도구 결과 그대로 서버가 말한다
    grounding = ""
    if direct.startswith(_GROUND):  # 지식 질문: 검색한 근거만 주고 모델이 말로 풀어 쓴다
        grounding, direct = direct[len(_GROUND):], ""
    system = f"{SYSTEM_PROMPT}\n\n{_context_block(req)}" + (f"\n\n{grounding}" if grounding else "")
    user_content = types.Content(role="user", parts=[types.Part.from_text(text=req.message)])
    contents = past + [user_content]
    used_model = model
    reply_text = direct

    for step in range(0 if direct else MAX_STEPS):
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0 if grounding else 0.2,
            tools=[TOOLS] if (step < MAX_STEPS - 1 and not grounding) else None,  # 사실을 이미 확보했으면 바로 말로 옮긴다
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        )
        resp, used_model = generate(contents, config, model)
        cand_content = resp.candidates[0].content if resp.candidates else None
        fn_calls = list(resp.function_calls or [])

        if not fn_calls:
            reply_text = clean_llm_text(re.sub(r"[*#`]+", "", resp.text or "").strip())
            if has_meta_leak(reply_text):  # 내부 점검 문구가 섞인 답은 버리고 아래 대체 문장을 쓴다
                reply_text = ""
            break

        if cand_content:
            contents.append(cand_content)

        fn_response_parts = []
        for call in fn_calls:
            fn_name = call.name or ""
            fn_args = dict(call.args or {})
            result, summary = _exec_tool(fn_name, fn_args, req, state)
            tools_used.append({
                "tool": fn_name,
                "label": TOOL_LABELS.get(fn_name, fn_name),
                "summary": summary,
            })
            fn_response_parts.append(
                types.Part.from_function_response(name=fn_name, response={"result": result})
            )
        contents.append(types.Content(role="user", parts=fn_response_parts))

    if not reply_text:
        action = (state.get("profile_update") or {}).get("action")
        if action == "saved":
            reply_text = "취향을 새로 저장했어요. 앞으로 이 기준에 맞춰 추천해 드릴게요."
        elif action == "dismissed":
            reply_text = "알겠어요. 기존 취향은 그대로 두고 이번 요청만 반영할게요."
        else:
            reply_text = "죄송해요. 답변을 정리하지 못했어요. 다시 한 번 말씀해 주세요."

    reply_text = _profile_safety_net(req, state, reply_text)

    model_content = types.Content(role="model", parts=[types.Part.from_text(text=reply_text)])
    with _session_lock:
        updated = (past + [user_content, model_content])[-MAX_HISTORY_TURNS:]
        _sessions[req.session_id] = updated

    return {
        "reply": reply_text,
        "speech": _to_speech(reply_text),
        "tools_used": tools_used,
        "profile_update": state["profile_update"],
        "detected_style": state["detected_style"],
        "model": used_model,
        "latency_s": round(time.perf_counter() - t0, 2),
    }
