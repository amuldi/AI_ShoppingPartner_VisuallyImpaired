"""모델 라우터: 작업 이름 → 모델 → 회사별 연결 계층(provider adapter).

호출하는 쪽은 작업 이름과 Pydantic 스키마만 넘기고, 어느 회사의 어떤 모델이 답했는지는
meta로만 받는다. 회사마다 다른 호출 방식은 여기서 흡수한다.
"""
import re
import time
from typing import TypeVar

from google.genai import types
from pydantic import BaseModel

from app.config import TASK_MODELS
from app.services.gemini import generate_with_fallback

T = TypeVar("T", bound=BaseModel)


def provider_of(model: str) -> str:
    if model.startswith("gemini"):
        return "gemini"
    if model.startswith("claude"):
        return "anthropic"
    if model.startswith("gpt") or re.match(r"o\d", model):
        return "openai"
    raise ValueError(f"알 수 없는 모델: {model}")


def _gemini_structured(model, system, contents, schema, fallback, thinking_low):
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=0,
        response_mime_type="application/json",
        response_schema=schema,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW) if thinking_low else None,
    )
    resp, used = generate_with_fallback(contents, config, model, fallback)
    parsed = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text)
    usage = resp.usage_metadata
    return parsed, used, getattr(usage, "prompt_token_count", None), getattr(usage, "candidates_token_count", None)


def generate_structured(
    task: str,
    system: str,
    contents: list,
    schema: type[T],
    model: str | None = None,
    fallback: bool = True,
    thinking_low: bool = True,
) -> tuple[T, dict]:
    """temperature 0 + JSON 스키마 강제로 구조화된 답을 받는다. 반환: (결과, meta)"""
    model = model or TASK_MODELS[task]
    provider = provider_of(model)
    t0 = time.perf_counter()
    if provider == "gemini":
        parsed, used, tin, tout = _gemini_structured(model, system, contents, schema, fallback, thinking_low)
    else:
        # 발표 단계는 Gemini만 운영한다. 다른 회사 어댑터는 같은 인터페이스로 추가 예정.
        raise NotImplementedError(f"{provider} 어댑터는 아직 연결하지 않았습니다 ({model}).")
    return parsed, {
        "task": task,
        "provider": provider,
        "model": used,
        "latency_s": round(time.perf_counter() - t0, 2),
        "input_tokens": tin,
        "output_tokens": tout,
    }
