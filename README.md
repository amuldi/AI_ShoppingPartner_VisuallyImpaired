# MOTI — 저시력자를 위한 AI 패션 쇼핑 파트너

옷의 택을 찍으면 Gemini(VLM)가 가격·사이즈·소재·세탁 정보를 읽고, 큰 글씨와 음성으로 알려 준다.
이어서 섬유 기준표를 검색(RAG)해 LLM이 품질 등급을 매기고, 네이버 쇼핑에서 같은 품번의 최저가를 찾아
사용자 설정(예산·중요도·선호 브랜드·사이즈)에 맞춘 100점 추천 점수를 코드가 계산한다.

```
택 사진 ─▶ ① 택 판독 (Gemini VLM, JSON 스키마) ─▶ 음성 안내
                │
                ├─▶ ② 품질 판정: 기준표 하이브리드 검색(임베딩+메타데이터) → LLM은 등급+근거만
                ├─▶ ③ 온라인 최저가: 네이버 쇼핑 검색, 품번 일치 상품만
                ▼
            ④ 추천 점수 (코드): 등급→점수, 사용자 가중치, 예산·사이즈 조건 → 출처 표시된 안내 문장
```

```
app/       Expo(React Native) 앱 — 고대비 UI, 카메라, 음성 안내
backend/   FastAPI 서버 — Gemini 호출, 택 판독, 요약
data/      택·의류 이미지와 판독 결과 (data/README.md 참고)
```

## 실행

준비: 루트에 `.env` (`GEMINI_API_KEY=...`, 선택: `NAVER_CLIENT_ID=...`, `NAVER_CLIENT_SECRET=...`), 폰에 **Expo Go** 앱 설치, 폰과 노트북이 같은 Wi-Fi.

**1. 서버** (터미널 1)
```bash
cd backend
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8010
```

**2. 앱** (터미널 2)
```bash
cd app
nvm use            # Node 22 (Expo SDK 58 요구사항)
npx expo start
```
화면의 QR 코드를 폰 카메라(iPhone) 또는 Expo Go(Android)로 찍는다.

노트북 IP가 바뀌면 `app/.env`의 `EXPO_PUBLIC_API_URL`을 고친다 (`ipconfig getifaddr en0`).

## API
| 경로 | 내용 |
|---|---|
| `GET /health` | 작업별 모델 배정, 모델 가용 상태, 네이버 키·TTS 유무 |
| `POST /api/tags/extract` | 택 사진(multipart `image`) → `tag`, `speech` |
| `POST /api/evaluate` | `{tag, prefs}` → 품질 등급·최저가·추천 점수·출처 표시 안내 문장 |
| `POST /api/chat` | 대화형 쇼핑 에이전트 (ReAct 도구 호출 5종 + 세션 대화 메모리) |
| `DELETE /api/chat/{session_id}` | 대화 세션 메모리 초기화 |
| `GET /api/tts` | 문장 → 자연스러운 음성(mp3, OpenAI TTS) |

## 평가 (backend 폴더에서)
```bash
.venv/bin/python -m scripts.run_extract                 # 택 판독 일괄 (성공한 것은 건너뜀)
.venv/bin/python -m scripts.eval_extract --init         # 정답 초안 → data/labels/tags.json 을 사진과 대조해 수정
.venv/bin/python -m scripts.eval_extract                # 항목별 판독 정확도
.venv/bin/python -m scripts.run_quality --repeat 3      # 품질 판정 일관성 (+ data/labels/quality.json 있으면 정확도)
```
결과: `data/results/`

## 접근성 기능
- **손가락 탐색 (기본 켜짐):** 화면을 손가락으로 훑으면 닿은 버튼의 이름과 기능을 읽어 주고, 두 번 탭하면 실행한다. 스크롤은 두 손가락. 기기 화면 낭독기(VoiceOver/TalkBack)가 켜져 있으면 겹치지 않도록 쉰다. 홈 오른쪽 위 손 모양 버튼이나 설정에서 끄고 켠다.
- **자연스러운 음성:** 루트 `.env`에 `OPENAI_API_KEY`를 넣으면 서버 `/api/tts`(OpenAI `gpt-4o-mini-tts`, 목소리 `coral`)로 읽는다. 같은 문장은 `data/cache/tts/`에 저장해 다시 과금하지 않는다. 키가 없거나 실패하면 기기의 가장 좋은 한국어 목소리로 대체한다.
- **테마:** 기본(밝은 카드형, 본문 대비 AA 이상)과 고대비(검정 + 노랑) 중 설정에서 고른다.
- **웹에서 확인:** `cd app && npx expo start --web` (서버 주소는 `EXPO_PUBLIC_API_URL`)

## 시연 모드 (Gemini 한도·장애 대비)
성공한 판독·품질 판정·최저가 결과를 `data/cache/`에 저장해 두고 다시 쓴다. 점수는 저장하지 않고 매번 현재 설정으로 다시 계산한다.
같은 사진은 파일 해시나 이미지 dHash(해밍 거리 6 이하)로 찾는다. 저장된 결과를 쓰면 앱에 "저장된 결과 (시연 모드)"가 표시된다.

```bash
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8010                          # 기본: 실패할 때만 저장 결과
MOTI_CACHE_MODE=prefer .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8010   # 녹화용: 저장 결과 먼저
.venv/bin/python -m scripts.seed_cache                                             # 일괄 판독 결과를 저장소에 넣기
```
녹화할 사진은 `data/tags/demo/`에 넣고 `run_extract` → `run_quality --only <이름>` → `seed_cache` 순서로 미리 돌려 둔다.

## 설계 원칙
- 사진에 보이는 것만 적고, 안 보이면 null — 추측 금지 (시스템 프롬프트 + JSON 스키마)
- 음성 안내 문장은 LLM이 아니라 코드가 만든다 → 가격·치수 숫자가 바뀔 위험 없음
- LLM은 점수를 내지 않는다. 품질은 등급(good/fair/poor/unknown)과 근거 문서 id만 출력하고, 검색되지 않은 문서를 인용하면 그 판정은 버린다
- 품번이 일치하지 않는 '비슷한 상품' 가격은 최저가로 말하지 않는다
- 안내 문장마다 출처(택 / AI 판단 / 계산 / 검색)를 붙여 화면에 표시한다
- 모델 라우터(`services/llm_router.py`): 작업 → 모델 배정은 `config.TASK_MODELS`, 회사별 호출 차이는 어댑터에서 흡수
- Gemini 과부하(503)·시간 초과(504)·한도 초과(429) 시 3.8 → 3.7 → 3.6 → 3.5 Flash → 3.5 / 3.1 Flash Lite 순으로 대체. 실패한 모델은 오류 종류별로 건너뜀(과부하 5분, 무응답 15분, 일일 한도 소진 1시간). 무료 등급 한도는 모델마다 따로(하루 20회)
