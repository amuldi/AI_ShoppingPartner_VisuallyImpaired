"""대화형 쇼핑 에이전트 (ReAct 도구 호출 + 세션 대화 메모리).

설계 원칙:
- 점수·가격 차이·예산 비교·순위 정렬 같은 숫자는 도구(코드)가 계산하고, LLM은 도구 결과를 쉬운 한국어로 전달한다.
- 소재·세탁·보풀 판단은 기준표 검색 도구(RAG)로 확인한 근거만 말한다.
- 도구로 확인하지 못한 할인·재고·온라인 가격은 추측하지 않는다.
- 세션별 대화 내역을 메모리에 유지해 "방금 본 옷", "그중에서 제일 싼 거" 같은 이어지는 질문에 답한다.
"""
import json
import re
import threading
import time
from typing import Any

from google.genai import types

from app.config import TASK_MODELS
from app.schemas import ChatRequest, Prefs, Weights
from app.services import cache, knowledge
from app.services.gemini import generate_with_fallback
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
}

SYSTEM_PROMPT = """당신은 저시력자를 위한 AI 쇼핑 파트너입니다.
사용자의 질문에 답할 때 반드시 아래 규칙을 지키세요.

1. 숫자와 계산은 직접 암산하지 말고 제공된 도구를 호출해 코드 계산 결과를 그대로 말하세요.
2. 소재·보풀·세탁·보온성 질문은 반드시 `search_fiber_knowledge` 도구로 기준표를 확인한 근거만 말하세요.
3. 본 옷 목록이나 비교 질문은 `list_seen_garments`나 `compare_garments` 도구를 호출하세요.
4. 예산이나 중요도를 바꿨을 때 점수는 `recalculate_with_prefs` 도구로 다시 계산하세요.
5. 도구로 확인하지 못한 매장 재고, 할인, 온라인 가격은 절대 지어내지 마세요.
6. 답변은 음성으로 바로 읽어 줄 수 있게 2~4문장의 짧고 쉬운 한국어('~합니다'/'~예요'체)로 답하세요.
   마크다운 기호(*, #, -, 백틱)나 글머리표는 쓰지 마세요.
7. 도구 결과의 budget_status를 그대로 따르세요. '가격 정보 없음'인 옷은 예산 안이라고도, 예산 초과라고도 말하지 말고
   '택에 가격이 없어 예산 안인지 알 수 없다'고 말하세요. 점수나 가격이 null이면 그 값을 추측하지 마세요.
8. 특정 옷의 혼용률·소재·세탁법은 [현재 쇼핑 상태]의 current_garment에 있는 값만 말하세요. current_garment가 없으면
   브랜드나 상품명으로 소재를 짐작하지 말고 '택을 다시 찍어 주세요'라고 말하세요.
"""

TOOLS = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="list_seen_garments",
            description="이번 쇼핑에서 본 옷 목록을 예산 충족 여부와 추천 점수순으로 정렬해 조회한다.",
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
            description="브랜드와 품번으로 네이버 쇼핑에서 같은 상품의 온라인 최저가를 검색한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "brand": types.Schema(type=types.Type.STRING, description="브랜드명"),
                    "product_code": types.Schema(type=types.Type.STRING, description="품번(STYLE NO)"),
                },
                required=["product_code"],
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


def _exec_tool(name: str, args: dict[str, Any], req: ChatRequest) -> tuple[dict[str, Any], str]:
    """도구를 실행하고 (LLM에 넘길 JSON 결과, 사용자에게 보여 줄 짧은 요약)을 반환한다."""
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
        a_idx, a = picked[0]
        b_idx, b = picked[1]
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
        brand = args.get("brand")
        code = args.get("product_code")
        pkey = cache.price_key(brand, code)
        hit = cache.get_price(pkey) if cache.MODE != "off" else None
        if hit:
            return hit, f"캐시 조회 ({hit.get('status')})"
        res = find_lowest_price(brand, code)
        if cache.MODE != "off" and res.get("status") == "ok":
            cache.put_price(pkey, res)
        return res, f"최저가 조회 ({res.get('status')})"

    return {"error": f"알 수 없는 도구: {name}"}, "알 수 없는 도구"


def _context_block(req: ChatRequest) -> str:
    ctx: dict[str, Any] = {
        "user_prefs": req.prefs.model_dump(),
        "seen_garments_count": len(req.history),
    }
    if req.current_tag:
        t = req.current_tag
        ctx["current_garment"] = {
            "brand": t.brand,
            "product_name": t.product_name,
            "product_code": t.product_code,
            "price_krw": t.price.amount_krw if t.price else None,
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


def run_chat(req: ChatRequest) -> dict[str, Any]:
    """ReAct 루프로 사용자 질문에 답하고, 세션 메모리를 갱신한다."""
    t0 = time.perf_counter()
    model = TASK_MODELS["chat_agent"]
    system = f"{SYSTEM_PROMPT}\n\n{_context_block(req)}"

    with _session_lock:
        past = list(_sessions.get(req.session_id, []))

    user_content = types.Content(role="user", parts=[types.Part.from_text(text=req.message)])
    contents = past + [user_content]
    tools_used: list[dict[str, str]] = []
    used_model = model
    reply_text = ""

    for step in range(MAX_STEPS):
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            tools=[TOOLS] if step < MAX_STEPS - 1 else None,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        )
        resp, used_model = generate_with_fallback(contents, config, model, fallback=True)
        cand_content = resp.candidates[0].content if resp.candidates else None
        fn_calls = list(resp.function_calls or [])

        if not fn_calls:
            reply_text = (resp.text or "").strip()
            break

        if cand_content:
            contents.append(cand_content)

        fn_response_parts = []
        for call in fn_calls:
            fn_name = call.name or ""
            fn_args = dict(call.args or {})
            result, summary = _exec_tool(fn_name, fn_args, req)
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
        reply_text = "죄송합니다. 답변을 정리하지 못했습니다. 다시 질문해 주세요."

    # 세션 메모리에는 사용자 질문과 최종 답변만 저장한다 (중간 도구 호출은 매 턴 최신 상태로 다시 조회)
    model_content = types.Content(role="model", parts=[types.Part.from_text(text=reply_text)])
    with _session_lock:
        updated = (past + [user_content, model_content])[-MAX_HISTORY_TURNS:]
        _sessions[req.session_id] = updated

    return {
        "reply": reply_text,
        "speech": _to_speech(reply_text),
        "tools_used": tools_used,
        "model": used_model,
        "latency_s": round(time.perf_counter() - t0, 2),
    }
