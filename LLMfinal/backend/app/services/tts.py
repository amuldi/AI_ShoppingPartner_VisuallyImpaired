"""자연스러운 음성 안내 (OpenAI TTS, 키가 없으면 무료 Edge TTS 신경망 음성).

같은 문장은 data/cache/tts/에 mp3로 저장해 다시 만들지 않는다(버튼 설명처럼 반복되는 문장은 한 번만 과금).
키가 없거나 호출이 실패하면 None을 돌려주고, 앱은 기기 음성으로 대체한다.
문서: https://platform.openai.com/docs/guides/text-to-speech
"""
import hashlib
import json
import logging
import os
import urllib.request

from app.config import DATA_DIR, OPENAI_API_KEY, OPENAI_TTS_MODEL, OPENAI_TTS_VOICE

log = logging.getLogger("moti.tts")
TTS_DIR = DATA_DIR / "cache" / "tts"
MAX_CHARS = 600
INSTRUCTIONS = (
    "저시력 사용자를 돕는 쇼핑 도우미입니다. 따뜻하고 차분한 한국어로, 또박또박 자연스럽게 말하세요. "
    "숫자와 가격은 정확하고 분명하게 읽으세요."
)


EDGE_VOICE = os.environ.get("MOTI_EDGE_VOICE", "ko-KR-SunHiNeural")


def _edge_ok() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


def available() -> bool:
    return bool(OPENAI_API_KEY) or _edge_ok()


def _edge(text: str) -> bytes | None:
    """무료 Microsoft Edge 신경망 음성. 키가 필요 없지만 인터넷 연결이 필요하다.
    일시적 429/연결 끊김이 잦아 최대 3번 짧게 재시도한다."""
    import asyncio
    import time
    import edge_tts

    async def run():
        out = bytearray()
        async for chunk in edge_tts.Communicate(text, EDGE_VOICE).stream():
            if chunk["type"] == "audio":
                out += chunk["data"]
        return bytes(out)

    for attempt in range(3):
        try:
            audio = asyncio.run(run())
            if audio:
                return audio
        except Exception as e:
            log.warning("Edge TTS 시도 %d/3 실패: %s", attempt + 1, e)
        if attempt < 2:
            time.sleep(0.25 * (attempt + 1))
    return None


def _key(text: str) -> str:
    if not OPENAI_API_KEY:
        return hashlib.sha256(f"edge|{EDGE_VOICE}|{text}".encode()).hexdigest()[:24]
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
    if not OPENAI_API_KEY:
        audio = _edge(text)
        if not audio:
            return None
        TTS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(audio)
        return path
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
