"""로컬 Qwen 모델 연결 계층 (엘리스 GPU 서버의 Ollama, SSH 터널로 접속).

google-genai 형식(contents·GenerateContentConfig)을 그대로 받아 Ollama /api/chat 형식으로 바꾸고,
응답도 genai 응답과 같은 모양(.text · .parsed · .function_calls · .candidates · .usage_metadata)으로 돌려준다.
그래서 택 판독·옷 분석·대화 에이전트 코드는 고치지 않고 모델 이름만 바꾸면 된다.
"""
import base64
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import urllib.error
import urllib.request
from google.genai import types

from app.config import OLLAMA_BASE_URL, OLLAMA_NUM_CTX, OLLAMA_TIMEOUT_S

# Ollama에 올린 모델 이름의 접두사. 이 이름으로 시작하면 Gemini 대신 Ollama로 보낸다.
LOCAL_PREFIXES = ("qwen", "gemma", "llama", "mistral", "ollama/")
MAX_ARRAY_ITEMS = 12  # 구조화 출력의 목록 길이 상한 (반복 루프 방지)
MAX_TOKENS_JSON = 1200  # 택 판독 JSON 최대 길이 (정상 출력은 300~600 토큰)
MAX_TOKENS_TEXT = 600  # 음성 답변(3~5문장)·도구 호출
LOCAL_THINK_TOOLS = os.environ.get("MOTI_LOCAL_THINK_TOOLS", "0") == "1"  # 도구 호출 단계에서 생각 모드 사용
TOOL_RULE = """

[도구 호출 규칙 — 반드시 지킬 것]
- 검색·계산·저장이 필요한 질문이면 답을 말하기 전에 먼저 해당 도구를 호출한다. "찾아 드릴게요", "잠시만 기다려 주세요"처럼 말만 하고 끝내지 않는다.
- 유행·인기 옷·매장 추천 → search_fashion_trends / 온라인 가격·매장가 비교 → lookup_online_price
- 상품 성분·소재 → search_product_materials / 섬유 특성·보풀·세탁 → search_fiber_knowledge
- 본 옷 목록·예산 안의 옷 → list_seen_garments / 옷끼리 비교 → compare_garments
- 예산·중요도 변경 → recalculate_with_prefs / 키·몸무게·체형·취향을 말함 → manage_user_profile(mode="save")
- 인사·감사처럼 도구가 필요 없는 말에만 바로 답한다."""


def is_local_model(model: str) -> bool:
    return model.startswith(LOCAL_PREFIXES)


def _ollama_name(model: str) -> str:
    return model.removeprefix("ollama/")


# ───────────────────────── 요청 변환 (genai → Ollama) ─────────────────────────

def _schema_to_json(s: Any) -> dict:
    """genai types.Schema → JSON Schema (도구 인자용)"""
    if isinstance(s, dict):
        return s
    out: dict[str, Any] = {}
    if s.type is not None:
        out["type"] = s.type.value.lower() if hasattr(s.type, "value") else str(s.type).lower()
    if s.description:
        out["description"] = s.description
    if s.enum:
        out["enum"] = list(s.enum)
    if s.items is not None:
        out["items"] = _schema_to_json(s.items)
    if s.properties:
        out["properties"] = {k: _schema_to_json(v) for k, v in s.properties.items()}
    if s.required:
        out["required"] = list(s.required)
    return out


def _inline_refs(schema: dict) -> dict:
    """Pydantic JSON 스키마를 Ollama 문법 제약용으로 다듬는다.
    - $ref/$defs를 펼친다.
    - 모든 속성을 required로 만든다(값은 null 허용). 선택 속성이 있으면 작은 모델이 순서를 건너뛰고
      목록 필드(uncertain_fields 등)를 끝없이 반복하는 문제가 실측으로 확인됐다.
    - 배열 길이에 상한을 둬서 반복 루프를 막는다.
    - uncertain_fields는 실제 필드 이름만 고르게 한다."""
    defs = schema.get("$defs", {})
    top_fields = [k for k in schema.get("properties", {}) if k != "uncertain_fields"]

    def walk(node, key=None):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]], key)
            out = {k: walk(v, k) for k, v in node.items() if k not in ("$defs", "title", "default", "description")}
            if out.get("type") == "object" and "properties" in out:
                out["required"] = list(out["properties"])
            if out.get("type") == "array":
                out.setdefault("maxItems", MAX_ARRAY_ITEMS)
                if key == "uncertain_fields" and top_fields:
                    out["items"] = {"type": "string", "enum": top_fields}
                    out["maxItems"] = 6
            return out
        if isinstance(node, list):
            return [walk(x, key) for x in node]
        return node

    return walk(schema)


def _tools_to_ollama(tools: list | None) -> list[dict] | None:
    if not tools:
        return None
    out = []
    for tool in tools:
        for fd in tool.function_declarations or []:
            params = _schema_to_json(fd.parameters) if fd.parameters else {"type": "object", "properties": {}}
            out.append({"type": "function", "function": {
                "name": fd.name, "description": fd.description or "", "parameters": params,
            }})
    return out or None


def _part_to_bits(part: Any) -> tuple[str, list[str], list[dict], list[dict]]:
    """Part 하나 → (텍스트, 이미지 base64 목록, 도구 호출 목록, 도구 결과 목록)"""
    if isinstance(part, str):
        return part, [], [], []
    if isinstance(part, types.Part):
        if part.text:
            return part.text, [], [], []
        if part.inline_data and part.inline_data.data:
            return "", [base64.b64encode(part.inline_data.data).decode()], [], []
        if part.function_call:
            fc = part.function_call
            return "", [], [{"function": {"name": fc.name, "arguments": dict(fc.args or {})}}], []
        if part.function_response:
            fr = part.function_response
            return "", [], [], [{"name": fr.name, "content": json.dumps(fr.response, ensure_ascii=False, default=str)}]
    return str(part), [], [], []


def _contents_to_messages(contents: Any, system: str | None) -> list[dict]:
    msgs: list[dict] = []
    if system:
        msgs.append({"role": "system", "content": system})
    if not isinstance(contents, list):
        contents = [contents]

    # 1) Part/문자열만 나열된 경우 → 사용자 메시지 1개 (택 판독·옷 분석)
    if not any(isinstance(c, types.Content) for c in contents):
        texts, images = [], []
        for p in contents:
            t, imgs, _, _ = _part_to_bits(p)
            if t:
                texts.append(t)
            images += imgs
        m = {"role": "user", "content": "\n\n".join(texts)}
        if images:
            m["images"] = images
        msgs.append(m)
        return msgs

    # 2) 대화(Content 목록) → 역할별 메시지 (대화 에이전트)
    for c in contents:
        texts, images, calls, results = [], [], [], []
        for p in c.parts or []:
            t, imgs, cs, rs = _part_to_bits(p)
            if t:
                texts.append(t)
            images += imgs
            calls += cs
            results += rs
        if results:
            for r in results:
                msgs.append({"role": "tool", "tool_name": r["name"], "content": r["content"]})
            continue
        role = "assistant" if c.role == "model" else "user"
        m: dict[str, Any] = {"role": role, "content": "\n".join(texts)}
        if images:
            m["images"] = images
        if calls:
            m["tool_calls"] = calls
        msgs.append(m)
    return msgs


# ───────────────────────── 응답 (Ollama → genai 모양) ─────────────────────────

@dataclass
class _Usage:
    prompt_token_count: int | None = None
    candidates_token_count: int | None = None


@dataclass
class _Candidate:
    content: types.Content


@dataclass
class LocalResponse:
    text: str
    function_calls: list[types.FunctionCall] = field(default_factory=list)
    candidates: list[_Candidate] = field(default_factory=list)
    usage_metadata: _Usage = field(default_factory=_Usage)
    parsed: Any = None


class OllamaError(RuntimeError):
    def __init__(self, status: int, text: str):
        super().__init__(f"Ollama {status}: {text[:200]}")
        self.status, self.text = status, text


def _post(path: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        f"{OLLAMA_BASE_URL}{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise OllamaError(e.code, e.read().decode(errors="replace")) from None


def generate_local(model: str, contents: Any, config: types.GenerateContentConfig | None) -> LocalResponse:
    config = config or types.GenerateContentConfig()
    system = config.system_instruction if isinstance(config.system_instruction, str) else None
    schema = config.response_schema
    structured = isinstance(schema, type) and hasattr(schema, "model_json_schema")
    if structured:
        # Gemini는 response_schema의 필드 설명을 직접 읽지만 Ollama 문법 제약은 형식만 강제한다.
        # 필드 의미(신체치수·할인가 등)를 알 수 있도록 설명이 담긴 스키마를 지시문에 붙인다.
        system = f"{system or ''}\n\n출력 JSON 스키마(필드 설명 포함):\n" + json.dumps(
            schema.model_json_schema(), ensure_ascii=False, separators=(",", ":")
        )
    body: dict[str, Any] = {
        "model": _ollama_name(model),
        "messages": _contents_to_messages(contents, system),
        "stream": False,
        "think": False,  # 택 판독·음성 답변은 깊은 추론보다 빠른 응답이 중요하다
        "keep_alive": "24h",
        "options": {
            "temperature": config.temperature if config.temperature is not None else 0.2,
            "num_ctx": OLLAMA_NUM_CTX,
            "num_predict": MAX_TOKENS_JSON if structured else MAX_TOKENS_TEXT,
        },
    }
    if structured:
        body["format"] = _inline_refs(schema.model_json_schema())
        body["options"]["temperature"] = 0
    elif config.response_mime_type == "application/json":
        body["format"] = "json"
    tools = _tools_to_ollama(config.tools)
    if tools:
        body["tools"] = tools
        # 작은 로컬 모델은 "확인해 드릴게요"라고 말만 하고 도구를 부르지 않는 경우가 많아 규칙을 덧붙인다.
        body["messages"][0]["content"] += TOOL_RULE
        # 생각 모드는 '어떤 도구를 부를지' 고르는 첫 단계에만 켠다. 도구 결과를 받은 뒤 답을 정리할 때는 끈다.
        if LOCAL_THINK_TOOLS and body["messages"][-1]["role"] == "user":
            body["think"] = True
            body["options"]["num_predict"] = 1500  # 생각 토큰 포함

    try:
        data = _post("/api/chat", body, OLLAMA_TIMEOUT_S)
    except OllamaError as e:
        if e.status != 400 or "think" not in e.text.lower():
            raise
        body.pop("think", None)  # 생각 모드를 지원하지 않는 모델
        data = _post("/api/chat", body, OLLAMA_TIMEOUT_S)

    msg = data.get("message") or {}
    text = (msg.get("content") or "").strip()
    fcs = [
        types.FunctionCall(
            id=f"call_{uuid.uuid4().hex[:8]}",
            name=tc["function"]["name"],
            args=tc["function"].get("arguments") or {},
        )
        for tc in msg.get("tool_calls") or []
    ]
    parts = [types.Part(function_call=fc) for fc in fcs] or [types.Part.from_text(text=text)]
    resp = LocalResponse(
        text=text,
        function_calls=fcs,
        candidates=[_Candidate(types.Content(role="model", parts=parts))],
        usage_metadata=_Usage(data.get("prompt_eval_count"), data.get("eval_count")),
    )
    if structured:
        if data.get("done_reason") == "length":
            raise ValueError(f"{model} 구조화 출력이 {MAX_TOKENS_JSON} 토큰에서 잘렸습니다 (반복 루프)")
        resp.parsed = schema.model_validate_json(text)
    return resp


def local_status(timeout: float = 2.0) -> dict[str, Any]:
    """헬스 체크: 엘리스 Ollama 서버 연결 여부와 올라와 있는 모델 목록"""
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=timeout) as r:
            models = [m["name"] for m in json.loads(r.read()).get("models", [])]
        return {"ok": True, "url": OLLAMA_BASE_URL, "models": models,
                "latency_ms": round((time.perf_counter() - t0) * 1000)}
    except Exception as e:
        return {"ok": False, "url": OLLAMA_BASE_URL, "error": type(e).__name__}


# ───────────────────────── 임베딩 (기준표 검색 RAG) ─────────────────────────

EMBED_QUERY_INSTRUCT = "Instruct: 의류 소재·옷 종류에 대한 질문에 맞는 섬유·의류 품질 기준 문서를 찾는다\nQuery: "


def embed_local(texts: list[str], model: str, is_query: bool = False) -> list[list[float]]:
    """Qwen3-Embedding으로 문장 벡터를 만든다. 질의에는 Qwen3-Embedding 권장 형식의 지시문을 붙인다.
    0.6B 임베딩(약 1GB)과 qwen3.5:4b(약 4GB)는 10GB VRAM에 함께 올라간다(OLLAMA_MAX_LOADED_MODELS=2)."""
    inputs = [EMBED_QUERY_INSTRUCT + t for t in texts] if is_query else texts
    data = _post("/api/embed", {"model": _ollama_name(model), "input": inputs, "keep_alive": "24h"},
                 OLLAMA_TIMEOUT_S)
    return data["embeddings"]
