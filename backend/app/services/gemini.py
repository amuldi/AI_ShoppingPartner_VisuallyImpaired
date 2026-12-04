import threading
import time
from functools import lru_cache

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

_down_until: dict[str, float] = {}
_lock = threading.Lock()


@lru_cache
def get_client() -> genai.Client:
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
    """모델별 현재 사용 가능 여부 (헬스 체크용)"""
    return {m: not _is_down(m) for m in FALLBACK_MODELS}


def generate_with_fallback(
    contents, config: types.GenerateContentConfig, model: str, fallback: bool = True, retries: int = 1
) -> tuple[types.GenerateContentResponse, str]:
    """과부하 오류는 짧게 재시도하고, 그래도 안 되면 다음 모델로 넘어간다.
    반환: (응답, 실제로 응답한 모델 이름)"""
    chain = [model] + ([m for m in FALLBACK_MODELS if m != model] if fallback else [])
    if fallback:  # 최근 실패한 모델은 뒤로 미룬다 (모두 실패 상태면 원래 순서대로)
        chain = [m for m in chain if not _is_down(m)] + [m for m in chain if _is_down(m)]
    last: Exception | None = None
    for m in chain:
        for attempt in range(retries + 1):
            try:
                resp = get_client().models.generate_content(model=m, contents=contents, config=config)
                with _lock:
                    _down_until.pop(m, None)
                return resp, m
            except errors.APIError as e:
                last = e
                if e.code not in NEXT_MODEL:
                    raise
                if e.code in QUICK_RETRY and attempt < retries and "PerDay" not in str(e):
                    time.sleep(1.0)
                    continue
            except Exception as e:  # 네트워크 시간 초과 등 (httpx.TimeoutException)
                if "timeout" not in type(e).__name__.lower() and "timed out" not in str(e).lower():
                    raise
                last = e
            _mark_down(m, last)
            break
    raise last  # type: ignore[misc]
