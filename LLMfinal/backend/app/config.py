from pathlib import Path
import os

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
load_dotenv(ROOT_DIR / ".env")


# 기본 모델은 Google Gemini (API). 키는 루트 .env 의 GEMINI_API_KEY.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# 택 읽기·품질 판정·대화 모두 같은 Flash 모델. 과부하(503)·시간 초과(504)·한도 초과(429) 때는 아래 순서로 대체한다.
GEMINI_MODEL = os.environ.get("MOTI_GEMINI_MODEL", "gemini-3.8-flash")
FALLBACK_MODELS = [
    "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash",
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
]
TAG_MODEL = os.environ.get("MOTI_TAG_MODEL", GEMINI_MODEL)

# (선택) 로컬 Qwen 모델 — 처음에 시도했던 방식. MOTI_MODEL_* 를 qwen3.5:4b 처럼 주면 Ollama(엘리스 GPU)로 간다.
# 비교 결과는 data/results/model_comparison.md. 맥에서는 backend/scripts/elice_tunnel.sh 로 접속한다.
OLLAMA_BASE_URL = os.environ.get("MOTI_OLLAMA_URL", "http://127.0.0.1:11435")
OLLAMA_NUM_CTX = int(os.environ.get("MOTI_OLLAMA_NUM_CTX", "8192"))
OLLAMA_TIMEOUT_S = float(os.environ.get("MOTI_OLLAMA_TIMEOUT_S", "60"))

# 작업 → 모델 배정 (모델 라우터). 환경변수 MOTI_MODEL_<작업 이름 대문자>로 바꿀 수 있다.
TASK_MODELS = {
    "tag_extract": TAG_MODEL,  # 택 사진 판독 (VLM)
    "quality_judge": GEMINI_MODEL,  # 기준표 근거 품질 등급 (RAG)
    "chat_agent": GEMINI_MODEL,  # 대화형 쇼핑 에이전트 (함수 호출)
}
TASK_MODELS = {task: os.environ.get(f"MOTI_MODEL_{task.upper()}", m) for task, m in TASK_MODELS.items()}

# 기준표 검색용 임베딩 모델 (qwen3-embedding:0.6b 처럼 주면 Ollama 사용)
EMBED_MODEL = os.environ.get("MOTI_EMBED_MODEL", "gemini-embedding-001")

# 네이버 쇼핑 검색 API (developers.naver.com 에서 발급, 루트 .env에 입력)
NAVER_CLIENT_ID = os.environ.get("NAVER_CLIENT_ID", "")
NAVER_CLIENT_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "")
# 네이버 쇼핑 검색 API가 2026-07-31 종료되어 SerpAPI(구글 쇼핑 검색 결과)를 쓴다. serpapi.com 에서 발급.
SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "")

# 자연스러운 음성 안내 (OpenAI TTS). 키가 없으면 앱이 기기 음성으로 대체한다.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_TTS_MODEL = os.environ.get("MOTI_TTS_MODEL", "gpt-4o-mini-tts")
OPENAI_TTS_VOICE = os.environ.get("MOTI_TTS_VOICE", "coral")
