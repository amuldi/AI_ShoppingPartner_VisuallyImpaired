import os
import re
import threading
import time

from google import genai
from google.genai import errors, types

from app.config import FALLBACK_MODELS, GEMINI_API_KEY

# 바로 실패하는 과부하(429/503)는 같은 모델로 한 번 더 시도한다.
QUICK_RETRY = {429, 500, 503}
# 시간 초과(504, 응답 없음)는 같은 모델을 다시 기다리지 않고 바로 다음 모델로 넘어간다.
NEXT_MODEL = QUICK_RETRY | {504}

REQUEST_TIMEOUT_MS = 30_000  # 택 한 장 판독은 정상일 때 5~15초
# 실패한 모델은 잠시 건너뛴다 (매 요청마다 죽은 모델을 기다리지 않도록)
COOLDOWN_S = 300  # 일시 과부하(429 분당·503)
COOLDOWN_TIMEOUT_S = 900  # 응답 없음(504·시간 초과): 기다리는 비용이 커서 더 오래
COOLDOWN_DAILY_S = 3600  # 일일 한도 소진: 하루 안에는 풀리지 않으므로 1시간

# 무료 등급은 모델마다 분당 호출 제한(약 15회)이 있다. MOTI_GEMINI_RPM=12 처럼 주면 모든 호출을 그 속도로 늘어놓는다(평가용).
RPM = float(os.environ.get("MOTI_GEMINI_RPM", "0"))
_next_slot = 0.0
_slot_lock = threading.Lock()
RATE_RETRIES = int(os.environ.get("MOTI_GEMINI_RATE_RETRIES", "2"))  # 분당 한도(429)는 알려 준 시간만큼 기다렸다가 같은 모델로 다시 시도

# 사용자가 기다리는 요청(대화·택 판독)이 분당 한도 때문에 오래 멈추지 않도록, 429 대기는 이 시간까지만 하고 넘으면 바로 다른 모델로 간다.
# 평가 스크립트처럼 오래 걸려도 되는 작업은 MOTI_GEMINI_MAX_WAIT_S=65 로 올린다.
MAX_WAIT_S = float(os.environ.get("MOTI_GEMINI_MAX_WAIT_S", "6"))
# 한 번의 요청에 쓸 수 있는 전체 시간(모든 대체 모델 합계). 넘으면 더 시도하지 않고 오류를 낸다. 0이면 제한 없음.
BUDGET_S = float(os.environ.get("MOTI_GEMINI_BUDGET_S", "45"))

_down_until: dict[str, float] = {}
_lock = threading.Lock()


_local = threading.local()


def get_client() -> genai.Client:
    """스레드마다 클라이언트를 따로 둔다(동시 호출 중 한쪽이 닫으면 다른 쪽도 끊기는 문제 방지)."""
    c = getattr(_local, "client", None)
    if c is None:
        c = _local.client = _new_client()
    return c


def _new_client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY가 없습니다. LLMfinal/.env 파일을 확인하세요 (.env.example 참고).")
    return genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))


def _cooldown_for(e: Exception) -> float:
    code = getattr(e, "code", None)
    if code == 429 and "PerDay" in str(e):
        return COOLDOWN_DAILY_S
    if code == 504 or not isinstance(e, errors.APIError):
        return COOLDOWN_TIMEOUT_S
    return COOLDOWN_S


def _mark_down(model: str, e: Exception):
    with _lock:
        _down_until[model] = time.monotonic() + _cooldown_for(e)


def _is_down(model: str) -> bool:
    return _down_until.get(model, 0) > time.monotonic()


def model_status() -> dict[str, bool]:
    """모델별 현재 사용 가능 여부 (헬스 체크용). 지정한 모델이 한도·과부하로 쉬는 중이어도 대체 모델이 남아 있으면 사용 가능으로 본다."""
    any_up = any(not _is_down(m) for m in FALLBACK_MODELS)
    return {m: any_up for m in FALLBACK_MODELS} | {"_down": [m for m in FALLBACK_MODELS if _is_down(m)]}


def _throttle():
    global _next_slot
    if RPM <= 0:
        return
    with _slot_lock:
        now = time.monotonic()
        wait = max(0.0, _next_slot - now)
        _next_slot = max(now, _next_slot) + 60.0 / RPM
    if wait:
        time.sleep(wait)


def _retry_after(e: Exception) -> float:
    m = re.search(r"retry in ([\d.]+)s", str(e))
    return min(float(m.group(1)) + 1, 65) if m else 30.0


def generate_with_fallback(
    contents, config: types.GenerateContentConfig, model: str, fallback: bool = True, retries: int = 1
) -> tuple[types.GenerateContentResponse, str]:
    """과부하 오류는 짧게 재시도하고, 그래도 안 되면 다음 모델로 넘어간다.
    반환: (응답, 실제로 응답한 모델 이름)"""
    chain = [model] + ([m for m in FALLBACK_MODELS if m != model] if fallback else [])
    if fallback:  # 최근 실패한 모델은 뒤로 미룬다 (모두 실패 상태면 원래 순서대로)
        chain = [m for m in chain if not _is_down(m)] + [m for m in chain if _is_down(m)]
    last: Exception | None = None
    deadline = time.monotonic() + BUDGET_S if BUDGET_S > 0 else float("inf")
    for m in chain:
        if last is not None and time.monotonic() > deadline:
            break  # 예산 초과: 사용자를 더 기다리게 하지 않는다
        attempt = 0
        rate_waits = 0
        while attempt <= retries:
            try:
                _throttle()
                resp = get_client().models.generate_content(model=m, contents=contents, config=config)
                with _lock:
                    _down_until.pop(m, None)
                return resp, m
            except errors.APIError as e:
                last = e
                if e.code not in NEXT_MODEL:
                    raise
                if e.code == 429 and "PerDay" not in str(e) and rate_waits < RATE_RETRIES and _retry_after(e) <= MAX_WAIT_S \
                        and time.monotonic() + _retry_after(e) < deadline:
                    rate_waits += 1
                    time.sleep(_retry_after(e))  # 짧게 기다리면 풀리는 한도만 같은 모델로 다시, 길면 다음 모델로
                    continue
                if e.code in QUICK_RETRY and attempt < retries and "PerDay" not in str(e):
                    attempt += 1
                    time.sleep(1.0)
                    continue
            except Exception as e:  # 네트워크 시간 초과 등 (httpx.TimeoutException)
                if "timeout" not in type(e).__name__.lower() and "timed out" not in str(e).lower():
                    raise
                last = e
            _mark_down(m, last)
            break
    raise last  # type: ignore[misc]


def embed(texts: list[str], model: str, task_type: str) -> list[list[float]]:
    """gemini-embedding-001 (문서 100개씩 나눠 호출)"""
    out: list[list[float]] = []
    for i in range(0, len(texts), 100):
        r = get_client().models.embed_content(
            model=model, contents=texts[i : i + 100], config=types.EmbedContentConfig(task_type=task_type)
        )
        out += [list(e.values) for e in r.embeddings]
    return out
