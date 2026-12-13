"""옷(의류 전체 모습) 사진 분석 서비스 (VLM + 사용자 체형·취향 맞춤 답변).

사용자가 "이 옷 어떤 옷이야?", "나한테 어울려?"처럼 옷 자체를 보여 주며 질문할 때
사진 속 옷의 종류·색상·핏·분위기·질감을 읽고 저장된 신체 정보·취향에 맞춰 음성으로 설명한다.
"""
import io
import json
import re
import time
from typing import Any

from google.genai import types
from PIL import Image, ImageOps

from app.services.tone import clean_llm_text, has_meta_leak, to_haeyo
from app.config import TASK_MODELS
from app.services.llm import generate

MAX_SIDE = 1280

SYSTEM_PROMPT = """당신은 저시력자를 돕는 따뜻하고 세심한 음성 AI 쇼핑 파트너입니다.
사용자가 옷을 카메라로 비추며 질문했습니다. 사진을 꼼꼼히 보고 아래 원칙에 따라 답하세요.

1. 사진에서 실제로 보이는 옷의 종류, 색상과 패턴, 핏(오버핏·슬림핏 등), 겉보기 질감·두께감, 전체적인 스타일 분위기를 알기 쉽게 설명하세요.
2. [사용자 프로필]에 키·몸무게·체형·좋아하는 스타일/소재가 있으면, 이 옷이 사용자의 체형과 취향에 잘 맞는지 구체적으로 연결해서 말해 주세요.
3. 사용자의 질문에 직접 답하세요. (예: "무슨 색이야?"면 색상을 먼저, "나한테 어울려?"면 체형·취향 궁합을 중심으로)
4. 만약 사진에 옷이 아니라 택/라벨이 찍혔다면 택에 보이는 글자를 읽어 주세요.
5. 사진이 너무 흔들리거나 어둡고 옷이 거의 안 보이면 억지로 추측하지 말고, 밝은 곳에서 옷이 잘 보이게 다시 비춰 달라고 부드럽게 안내하세요.
6. 귀로 듣는 음성 답변이므로 한 문단, 3~5문장의 자연스러운 한국어로만 답하세요. 별표·샵·하이픈·번호 목록 같은 기호는 쓰지 마세요.
7. 말투는 처음부터 끝까지 반드시 '~해요'체 하나로만 통일하세요. 예: "차분한 베이지색이에요.", "목 부분이 넉넉해 보여요." '~합니다/~입니다' 같은 격식체, 반말, 한자·중국어·영어 단어는 쓰지 마세요.
7. 사진에 실제로 보이지 않는 글자·라벨 문구·소재 이름·가격은 절대 지어내지 마세요. 소재는 '면처럼 보여요'처럼 겉보기 느낌으로만 말하세요.
"""


def _prepare_image(data: bytes) -> tuple[bytes, str]:
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    return buf.getvalue(), "image/jpeg"


def _to_speech(text: str) -> list[str]:
    clean = re.sub(r"[*_`#]+", "", text).strip()
    parts = [s.strip() for s in re.split(r"(?<=[.!?다요])\s+|\n+", clean) if s.strip()]
    return parts or ([clean] if clean else [])


def analyze_garment(
    image_bytes: bytes,
    question: str = "이 옷 어떤 옷이야?",
    user_profile: dict[str, Any] | None = None,
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    data, mime = _prepare_image(image_bytes)
    model = TASK_MODELS["tag_extract"]

    ctx_parts = [f"[사용자 질문]\n{question.strip() or '이 옷 어떤 옷이야?'}"]
    if user_profile and user_profile.get("onboarded"):
        ctx_parts.append(f"[사용자 프로필]\n{json.dumps(user_profile, ensure_ascii=False)}")
    else:
        # 프로필이 없을 때 작은 로컬 모델이 키·몸무게를 지어내는 일이 있어(실측) 명시한다.
        ctx_parts.append("[사용자 프로필]\n저장된 신체 정보·취향 없음. 키·몸무게·체형·취향을 추측하거나 지어내지 말고 옷 설명만 하세요.")
    if prefs:
        ctx_parts.append(f"[쇼핑 기준]\n{json.dumps(prefs, ensure_ascii=False)}")

    contents = [
        types.Part.from_bytes(data=data, mime_type=mime),
        "\n\n".join(ctx_parts),
    ]
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        temperature=0.2,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
    )
    resp, used_model = generate(contents, config, model)
    reply = clean_llm_text(re.sub(r"[*#`]+", "", resp.text or "").strip())
    if has_meta_leak(reply):  # 내부 점검 문구가 섞인 답은 읽어 주지 않는다
        reply = ""
    reply = reply or "옷을 잘 알아보지 못했어요. 밝은 곳에서 다시 보여 주세요."
    return {
        "reply": reply,
        "speech": _to_speech(reply),
        "model": used_model,
        "latency_s": round(time.perf_counter() - t0, 2),
    }
