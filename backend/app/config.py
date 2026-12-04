from pathlib import Path
import os

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
load_dotenv(ROOT_DIR / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# 택 읽기는 빠르고 저렴한 Flash를 기본으로 쓴다. 평가 때 Pro와 비교한다.
TAG_MODEL = os.environ.get("MOTI_TAG_MODEL", "gemini-3.8-flash")
# 과부하(503)·시간 초과(504)·한도 초과(429) 때 차례로 시도할 대체 모델.
# 무료 등급 한도는 모델마다 따로 잡히므로(모델당 하루 20회) Lite 모델을 끝에 두어 시연이 끊기지 않게 한다.
FALLBACK_MODELS = [
    "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash",
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
]

# 작업 → 모델 배정 (모델 라우터). 환경변수 MOTI_MODEL_<작업 이름 대문자>로 바꿀 수 있다.
# 지금은 모두 Gemini. 이후 Claude·GPT 어댑터를 붙이고 작업별 평가 결과로 배정을 정한다.
TASK_MODELS = {
    "tag_extract": TAG_MODEL,  # 택 사진 판독 (VLM)
    "quality_judge": "gemini-3.8-flash",  # 기준표 근거 품질 등급 (RAG)
    "chat_agent": "gemini-3.8-flash",  # 대화형 쇼핑 에이전트 (ReAct 도구 호출)
}
TASK_MODELS = {task: os.environ.get(f"MOTI_MODEL_{task.upper()}", m) for task, m in TASK_MODELS.items()}

# 기준표 검색용 임베딩 모델
EMBED_MODEL = os.environ.get("MOTI_EMBED_MODEL", "gemini-embedding-001")

# 네이버 쇼핑 검색 API (developers.naver.com 에서 발급, 루트 .env에 입력)
NAVER_CLIENT_ID = os.environ.get("NAVER_CLIENT_ID", "")
NAVER_CLIENT_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "")

# 자연스러운 음성 안내 (OpenAI TTS). 키가 없으면 앱이 기기 음성으로 대체한다.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_TTS_MODEL = os.environ.get("MOTI_TTS_MODEL", "gpt-4o-mini-tts")
OPENAI_TTS_VOICE = os.environ.get("MOTI_TTS_VOICE", "coral")

if not GEMINI_API_KEY:
    raise RuntimeError(f"GEMINI_API_KEY가 없습니다. {ROOT_DIR / '.env'} 파일을 확인하세요.")
