"""모델 라우터: 작업 이름 → 모델(기본 Gemini, 선택 Qwen) → 구조화 출력.

호출하는 쪽은 작업 이름과 Pydantic 스키마만 넘기고, 어느 모델이 답했는지는 meta로만 받는다.
JSON 스키마는 Gemini는 response_schema, Qwen은 Ollama 문법 제약(format)으로 강제한다.
"""
import time
from typing import TypeVar

from google.genai import types
from pydantic import BaseModel

from app.config import TASK_MODELS
from app.services.llm import generate, provider_of

T = TypeVar("T", bound=BaseModel)


def generate_structured(
    task: str,
    system: str,
    contents: list,
    schema: type[T],
    model: str | None = None,
    fallback: bool = True,  # Gemini 과부하 때 다음 모델로 넘어갈지
    thinking_low: bool = True,
) -> tuple[T, dict]:
    """temperature 0 + JSON 스키마 강제로 구조화된 답을 받는다. 반환: (결과, meta)"""
    model = model or TASK_MODELS[task]
    config = types.GenerateContentConfig(
        system_instruction=system, temperature=0, response_mime_type="application/json", response_schema=schema,
    )
    t0 = time.perf_counter()
    resp, used = generate(contents, config, model, fallback=fallback)
    usage = resp.usage_metadata
    parsed = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text)
    return parsed, {
        "task": task,
        "provider": provider_of(used),
        "model": used,
        "latency_s": round(time.perf_counter() - t0, 2),
        "input_tokens": getattr(usage, "prompt_token_count", None),
        "output_tokens": getattr(usage, "candidates_token_count", None),
    }
