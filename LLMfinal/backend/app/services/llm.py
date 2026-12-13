"""모델 호출 계층: 모든 LLM·VLM 호출은 엘리스 GPU 서버의 로컬 Qwen(Ollama)으로 간다.

외부 상용 LLM API(Gemini 등)는 쓰지 않는다. 연결이 순간적으로 끊기거나 시간이 초과되면 같은 모델로
한 번 더 시도하고, 그래도 안 되면 앱이 읽어 줄 수 있는 오류를 낸다(friendly_error 참고).
메시지 형식은 기존 코드와 맞추려고 google-genai의 types(Content·Part·Tool 등)를 자료 구조로만 쓴다.
"""
import socket
import threading
import time
import urllib.error

from app.config import TASK_MODELS
from app.services.qwen import LocalResponse, generate_local, local_status

RETRY_ERRORS = (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError)
COOLDOWN_S = 20  # 연결 실패 직후 잠깐은 바로 실패를 돌려준다(요청마다 시간 초과를 기다리지 않도록)

_down_until: dict[str, float] = {}
_lock = threading.Lock()


class LocalModelUnavailable(RuntimeError):
    """엘리스 Qwen 서버(SSH 터널)에 연결할 수 없음"""


def generate(contents, config, model: str, retries: int = 1) -> tuple[LocalResponse, str]:
    """반환: (응답, 응답한 모델 이름)"""
    if _down_until.get(model, 0) > time.monotonic():
        raise LocalModelUnavailable(f"{model}: 엘리스 서버 연결 대기 중")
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
    """헬스 체크: 작업별 배정 모델이 엘리스 서버에 올라와 있는지"""
    st = local_status()
    loaded = set(st.get("models", []))
    return {m: st["ok"] and m in loaded for m in dict.fromkeys(TASK_MODELS.values())}
