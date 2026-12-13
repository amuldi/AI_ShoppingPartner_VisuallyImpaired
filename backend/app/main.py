import asyncio
import logging
import time

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
import json

from app.config import TASK_MODELS
from app.schemas import ChatRequest, ChatResponse, EvaluateRequest, TagInfo
from app.services import agent, cache, garment_analyzer, tts
from app.services.llm import LocalModelUnavailable, model_status
from app.services.qwen import local_status
from app.services.naver_shop import available as price_search_available, find_lowest_price
from app.services.quality import judge_quality
from app.services.scoring import evaluate as score
from app.services.tag_extractor import extract_tag
from app.services.tag_summary import summarize_tag
from app.services.tone import to_haeyo

log = logging.getLogger("moti")
app = FastAPI(title="저시력자를 위한 AI 쇼핑 파트너 API", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

MAX_UPLOAD = 10 * 1024 * 1024


def friendly_error(e: Exception) -> str:
    """앱이 그대로 소리 내어 읽으므로 짧은 한국어로 바꾼다. 원문은 서버 로그에 남긴다."""
    code = getattr(e, "code", None)
    msg = str(e)
    if isinstance(e, LocalModelUnavailable):
        return "AI 서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요."
    if "잘렸습니다" in msg or "validation error" in msg.lower():
        return "사진을 정확히 읽지 못했습니다. 택이 화면에 꽉 차게 다시 찍어 주세요."
    if code in (500, 503, 504) or "timeout" in type(e).__name__.lower() or "timed out" in msg:
        return "AI 서버가 응답하지 않습니다. 잠시 후 다시 시도해 주세요."
    if "cannot identify image" in msg:
        return "사진 파일을 열 수 없습니다. 다시 찍어 주세요."
    return "처리 중 오류가 났습니다. 다시 시도해 주세요."


async def cached_call(live, get, put, ok=lambda v: True, should_cache=lambda v: True):
    """MOTI_CACHE_MODE에 따라 실제 호출과 저장된 결과를 고른다. 반환: (결과, 저장된 결과인지)"""
    if cache.MODE == "prefer" and (hit := get()):
        return hit, True
    try:
        value = await live()
        if not ok(value):
            raise RuntimeError("실패 응답")
    except Exception:
        if cache.MODE != "off" and (hit := get()):
            log.warning("실제 호출 실패 → 저장된 결과 사용", exc_info=True)
            return hit, True
        raise
    if cache.MODE != "off" and should_cache(value):
        put(value)
    return value, False


@app.get("/health")
def health():
    return {"ok": True, "models": TASK_MODELS, "available": model_status(), "local_llm": local_status() if any(not v.startswith("gemini") for v in TASK_MODELS.values()) else None,
            "price_search": price_search_available(),
            "cache_mode": cache.MODE, "tts": tts.available()}


@app.get("/api/tts")
async def speak(text: str = Query(..., max_length=tts.MAX_CHARS)):
    """문장 → 자연스러운 음성(mp3). 쓸 수 없으면 503, 앱은 기기 음성으로 대체한다."""
    path = await run_in_threadpool(tts.synthesize, to_haeyo(text))  # 어떤 문장이든 같은 말투로 읽는다
    if path is None:
        raise HTTPException(503, "tts_unavailable")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/tags/extract")
async def extract(image: UploadFile = File(...)) -> dict:
    data = await image.read()
    if not data:
        raise HTTPException(400, "빈 이미지입니다.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "이미지가 10MB를 넘습니다.")

    async def live():
        info, meta = await run_in_threadpool(extract_tag, data)
        return {"tag": info.model_dump(mode="json"), "meta": meta}

    try:
        res, cached = await cached_call(
            live,
            lambda: cache.get_extract(data),
            lambda v: cache.put_extract(data, v["tag"], v["meta"]),
            # 거의 못 읽은 사진(poor)은 캐시하지 않는다 (나중에 더 잘 읽힐 수 있도록)
            should_cache=lambda v: v["tag"].get("readability") != "poor",
        )
    except Exception as e:  # Gemini 오류, 이미지 디코딩 오류 등
        log.exception("택 판독 실패")
        raise HTTPException(502, friendly_error(e)) from e
    tag = TagInfo.model_validate(res["tag"])
    meta = {**res["meta"], "cached": cached}
    return {"tag": tag.model_dump(mode="json"), "speech": [to_haeyo(x) for x in summarize_tag(tag)], "meta": meta}


@app.post("/api/evaluate")
async def evaluate(req: EvaluateRequest) -> dict:
    """판독된 택 → 품질 판정(RAG+LLM)과 온라인 최저가 검색을 동시에 → 코드가 추천 점수 계산."""
    t0 = time.perf_counter()
    tag = req.tag

    tag_json = tag.model_dump(mode="json")
    qkey = cache.quality_key(tag_json, req.garment_type.value if req.garment_type else None)
    pkey = cache.price_key(tag.brand, tag.product_code)

    async def quality_task():
        return await cached_call(
            lambda: run_in_threadpool(judge_quality, tag, req.garment_type),
            lambda: cache.get_quality(qkey), lambda v: cache.put_quality(qkey, v),
        )

    async def price_task():
        if not req.search_price:
            return {"status": "skipped", "matches": [], "lowest": None}, False
        try:  # 검색이 실패해도 점수는 낸다 (가격 항목만 빠짐)
            garment_hint = req.garment_type.value if req.garment_type else None
            return await cached_call(
                lambda: run_in_threadpool(
                    find_lowest_price, tag.brand, tag.product_code, tag.product_name, garment_hint
                ),
                lambda: cache.get_price(pkey),
                # 찾은 결과만 저장한다 (키 없음·못 찾음을 저장하면 나중에 키를 넣어도 계속 그 결과가 나온다)
                lambda v: cache.put_price(pkey, v) if v["status"] == "ok" else None,
                ok=lambda v: v["status"] != "error",
            )
        except Exception:
            return {"status": "error", "matches": [], "lowest": None}, False

    try:
        (quality, q_cached), (price, p_cached) = await asyncio.gather(quality_task(), price_task())
    except Exception as e:
        log.exception("품질 판정 실패")
        raise HTTPException(502, friendly_error(e)) from e
    result = score(tag, req.prefs, quality, price)
    for line in result.get("lines", []):
        line["text"] = to_haeyo(line["text"])
    return {
        "score": result,
        "quality": quality,
        "price": price,
        "speech": [l["text"] for l in result["lines"]],
        "cached": q_cached or p_cached,
        "latency_s": round(time.perf_counter() - t0, 2),
    }


@app.post("/api/garment/analyze")
async def analyze_garment_endpoint(
    image: UploadFile = File(...),
    question: str = Form("이 옷 어떤 옷이야?"),
    user_profile: str = Form(""),
    prefs: str = Form(""),
) -> dict:
    """옷 사진 + 음성 질문 → 옷의 특징과 내 체형·취향 궁합을 음성 안내 문장으로 반환."""
    data = await image.read()
    if not data:
        raise HTTPException(400, "빈 이미지입니다.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "이미지가 10MB를 넘습니다.")

    prof_obj = None
    prefs_obj = None
    try:
        if user_profile:
            prof_obj = json.loads(user_profile)
        if prefs:
            prefs_obj = json.loads(prefs)
    except Exception:
        pass

    try:
        return await run_in_threadpool(garment_analyzer.analyze_garment, data, question, prof_obj, prefs_obj)
    except Exception as e:
        log.exception("옷 사진 분석 실패")
        raise HTTPException(502, friendly_error(e)) from e


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> dict:
    """대화형 쇼핑 에이전트 (ReAct 도구 호출 + 세션 대화 메모리)."""
    try:
        return await run_in_threadpool(agent.run_chat, req)
    except Exception as e:
        log.exception("대화 에이전트 실패")
        raise HTTPException(502, friendly_error(e)) from e


@app.delete("/api/chat/{session_id}")
def clear_chat(session_id: str) -> dict:
    agent.reset_session(session_id)
    return {"ok": True}


@app.post("/api/client-log", include_in_schema=False)
async def client_log(payload: dict) -> dict:
    """휴대폰 브라우저에서 생긴 문제(음성 인식 실패 등)를 서버 로그에 남긴다. 원인 파악용."""
    log.warning("CLIENT %s", json.dumps(payload, ensure_ascii=False)[:600])
    return {"ok": True}


# ---- 휴대폰 시연용: 웹 빌드(app/dist)를 같은 주소에서 제공 ----
# `npx expo export -p web --output-dir dist`로 만든 단일 페이지 앱. API(/api, /health)보다 뒤에 등록해 API를 가리지 않는다.
from app.config import ROOT_DIR  # noqa: E402

WEB_DIST = ROOT_DIR / "app" / "dist"


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    if not (WEB_DIST / "index.html").exists() or path.startswith("api/"):
        raise HTTPException(404, "Not Found")
    target = (WEB_DIST / path).resolve()
    if path and target.is_file() and WEB_DIST.resolve() in target.parents:
        return FileResponse(target)
    return FileResponse(WEB_DIST / "index.html")  # /chat, /settings 등은 앱 라우터가 처리
