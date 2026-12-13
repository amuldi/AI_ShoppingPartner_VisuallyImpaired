"""모델 호출 계층: 모델 이름으로 회사를 고른다.

- `gemini-*` → Google Gemini API (기본). 과부하·시간 초과면 다음 Gemini 모델로 넘어간다(app/services/gemini.py).
- 그 밖의 이름(`qwen3.5:4b` 등) → 엘리스 GPU의 Ollama (app/services/qwen.py, 선택 사항).

두 경로 모두 google-genai의 types(Content·Part·Tool)로 메시지를 받고, 응답도 같은 모양
(.text · .parsed · .function_calls · .candidates · .usage_metadata)으로 돌려준다.
"""
import socket
import threading
import time
import urllib.error

from google.genai import types

from app.config import TASK_MODELS
from app.services import gemini
from app.services.qwen import generate_local, local_status

RETRY_ERRORS = (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError)
COOLDOWN_S = 20  # 로컬 서버 연결 실패 직후 잠깐은 바로 실패를 돌려준다

_down_until: dict[str, float] = {}
_lock = threading.Lock()


class LocalModelUnavailable(RuntimeError):
    """로컬(엘리스 Qwen) 서버에 연결할 수 없음"""


def is_gemini(model: str) -> bool:
    return model.startswith("gemini")


def provider_of(model: str) -> str:
    return "gemini" if is_gemini(model) else "ollama"


def generate(contents, config, model: str, retries: int = 1, fallback: bool = True):
    """반환: (응답, 응답한 모델 이름)"""
    if is_gemini(model):
        if getattr(config, "thinking_config", None) is None:  # 생각 시간을 줄여 응답을 빠르게
            config.thinking_config = types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
        return gemini.generate_with_fallback(contents, config, model, fallback, retries)
    if _down_until.get(model, 0) > time.monotonic():
        raise LocalModelUnavailable(f"{model}: 서버 연결 대기 중")
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = generate_local(model, contents, config)
            with _lock:
                _down_until.pop(model, None)
            return resp, model
        except RETRY_ERRORS as e:
            last = e
            if attempt < retries:
                time.sleep(0.8)
    with _lock:
        _down_until[model] = time.monotonic() + COOLDOWN_S
    raise LocalModelUnavailable(f"{model}: {type(last).__name__}: {last}") from last


def model_status() -> dict:
    """헬스 체크: 작업별 배정 모델을 지금 쓸 수 있는지"""
    models = list(dict.fromkeys(TASK_MODELS.values()))
    out = {}
    local = None
    for m in models:
        if is_gemini(m):
            out[m] = bool(gemini.model_status().get(m, True))
        else:
            local = local or local_status()
            out[m] = local["ok"] and m in set(local.get("models", []))
    return out
