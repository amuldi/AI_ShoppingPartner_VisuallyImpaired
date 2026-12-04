"""자연스러운 음성 안내 (OpenAI TTS).

같은 문장은 data/cache/tts/에 mp3로 저장해 다시 만들지 않는다(버튼 설명처럼 반복되는 문장은 한 번만 과금).
키가 없거나 호출이 실패하면 None을 돌려주고, 앱은 기기 음성으로 대체한다.
문서: https://platform.openai.com/docs/guides/text-to-speech
"""
import hashlib
import json
import logging
import urllib.request

from app.config import DATA_DIR, OPENAI_API_KEY, OPENAI_TTS_MODEL, OPENAI_TTS_VOICE

log = logging.getLogger("moti.tts")
TTS_DIR = DATA_DIR / "cache" / "tts"
MAX_CHARS = 600
INSTRUCTIONS = (
    "저시력 사용자를 돕는 쇼핑 도우미입니다. 따뜻하고 차분한 한국어로, 또박또박 자연스럽게 말하세요. "
    "숫자와 가격은 정확하고 분명하게 읽으세요."
)


def available() -> bool:
    return bool(OPENAI_API_KEY)


def _key(text: str) -> str:
    return hashlib.sha256(f"{OPENAI_TTS_MODEL}|{OPENAI_TTS_VOICE}|{INSTRUCTIONS}|{text}".encode()).hexdigest()[:24]


def synthesize(text: str):
    """반환: mp3 파일 경로 또는 None(사용 불가·실패)."""
    text = text.strip()[:MAX_CHARS]
    if not text:
        return None
    path = TTS_DIR / f"{_key(text)}.mp3"
    if path.exists():
        return path
    if not available():
        return None
    body = json.dumps({
        "model": OPENAI_TTS_MODEL,
        "voice": OPENAI_TTS_VOICE,
        "input": text,
        "instructions": INSTRUCTIONS,
        "response_format": "mp3",
    }).encode()
    req = urllib.request.Request(
        "https://api.openai.com/v1/audio/speech", data=body, method="POST",
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            audio = r.read()
    except Exception:
        log.exception("TTS 실패")
        return None
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    path.write_bytes(audio)
    return path
