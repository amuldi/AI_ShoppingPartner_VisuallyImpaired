<div align="center">

# AI 쇼핑 파트너

**옷 택을 찍으면, 읽고 · 판단하고 · 말로 답합니다.**

저시력자가 옷가게에서 혼자 판단할 수 있도록<br>
택 사진 한 장을 음성 안내, 품질 판정, 추천 점수, 말로 하는 대화로 이어 주는 음성 중심 앱입니다.

![Expo](https://img.shields.io/badge/Expo-SDK%2058-000020?logo=expo&logoColor=fff)
![React Native](https://img.shields.io/badge/React%20Native-0.88-61DAFB?logo=react&logoColor=111)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=fff)
![Gemini](https://img.shields.io/badge/Gemini-VLM%20%C2%B7%20RAG%20%C2%B7%20Agent-4285F4?logo=googlegemini&logoColor=fff)
![TypeScript](https://img.shields.io/badge/TypeScript-6.0-3178C6?logo=typescript&logoColor=fff)

<br>

<img src="docs/assets/idle.png" alt="대기: 흰색 입자 구" width="200">&nbsp;
<img src="docs/assets/listening.png" alt="듣는 중: 초록색으로 커진 구" width="200">&nbsp;
<img src="docs/assets/thinking.png" alt="확인 중: 노란색 구" width="200">&nbsp;
<img src="docs/assets/speaking.png" alt="말하는 중: 흰색 구와 스피커 아이콘" width="200">

<sub>대기 · 듣는 중 · 확인 중 · 말하는 중</sub>

</div>

<br>

| | |
| --- | --- |
| **글자 없는 첫 화면** | 검은 배경의 입자 구 하나와 큰 아이콘 버튼. 상태는 색·움직임·아이콘·음성으로 알림 |
| **톡 · 꾹 · 밀기** | 톡하면 촬영, 꾹 누르면 질문, 밀면 지난 대화·멈춤·설정 |
| **추측하지 않는 택 인식** | 안 보이는 값은 `null`, 흐린 사진은 다시 찍기 안내 |
| **근거 있는 품질 판정** | 섬유 기준표 25개를 검색(RAG)해 등급과 근거 문서를 함께 출력 |
| **점수는 코드가 계산** | LLM은 점수를 내지 않음. 같은 입력이면 같은 계산 |
| **말로 하는 비교** | 도구 5종을 고르는 ReAct 에이전트와 대화 메모리 |

## 목차

1. [개발 목적](#개발-목적)
2. [사용 방법](#사용-방법)
3. [주요 기능](#주요-기능)
4. [사용 기술](#사용-기술)
5. [아키텍처](#아키텍처)
6. [계산식](#계산식)
7. [신뢰 원칙](#신뢰-원칙)
8. [평가 결과](#평가-결과)
9. [실행 방법](#실행-방법)
10. [API](#api)
11. [파일 구조](#파일-구조)
12. [한계와 다음 계획](#한계와-다음-계획)
13. [데이터 출처](#데이터-출처)

## 개발 목적

저시력자는 옷가게에서 세 번 막힙니다.

| 막히는 곳 | 상황 | 이 앱의 대응 |
| --- | --- | --- |
| **읽기** | 택의 작은 글씨와 세탁 기호 | 사진을 읽어 음성으로 안내 |
| **판단** | 이 소재가 좋은 옷인지 | 섬유 기준표를 근거로 품질 등급 |
| **비교** | 예산 안인지, 아까 본 옷보다 나은지 | 본 옷을 기억하고 말로 비교 |

## 사용 방법

| 동작 | 결과 | 같은 기능의 버튼 |
| --- | --- | --- |
| 화면 **톡** | 카메라로 택 촬영 | 카메라 · 사진 불러오기 |
| **꾹** 누르고 말하기 | 음성 질문 | 마이크 (눌러 시작, 다시 눌러 종료 · 최대 30초) |
| **좌우**로 밀기 | 이전·다음 대화 다시 듣기 | 이전 · 다음 |
| **아래**로 밀기 | 말하기·녹음·대기 중인 질문 취소 | 네모 버튼 |
| **위**로 밀기 | 설정 열기 | 톱니 버튼 |

| 구의 모습 | 상태 |
| --- | --- |
| 흰색, 천천히 | 대기 |
| 초록색, 커짐 | 듣는 중 |
| 노란색, 빠른 회전 | 확인 중 (오래 걸리면 음성으로 알림) |
| 흰색, 떨림 | 말하는 중 |

## 주요 기능

### 1. 택 인식 (VLM + 구조화 출력)

사진에서 브랜드, 품번, 가격, 사이즈, 혼용률, 제조국 등을 정해진 JSON 스키마로 받습니다. 아래는 실제 택 인식 결과의 일부를 간추린 것입니다.

```json
{
  "readability": "good",
  "brand": "Columbia",
  "size": "100(L)",
  "price": null,
  "composition": ["충전재: 거위솜털 90%"],
  "uncertain_fields": []
}
```

택 결과를 읽어 주는 문장은 LLM이 아니라 코드가 이 데이터로 조립합니다.

### 2. 품질 판정 (하이브리드 RAG)

- 임베딩 코사인 유사도에, 섬유나 옷 종류가 직접 일치하는 문서는 **+0.25**
- **내구성·보풀 / 관리 편의 / 착용감 / 용도 적합성** 네 항목을 `good` `fair` `poor` `unknown`으로 판정
- 검색되지 않은 문서를 근거로 대면 인정하지 않음

### 3. 대화 에이전트 (ReAct + 메모리)

| 도구 | 하는 일 |
| --- | --- |
| `list_seen_garments` | 본 옷 순위 조회 |
| `compare_garments` | 옷 비교 계산 |
| `search_fiber_knowledge` | 소재 기준표 검색 |
| `recalculate_with_prefs` | 조건을 바꿔 다시 계산 |
| `lookup_online_price` | 온라인 최저가 검색 (네이버 키 필요) |

한 질문에 최대 4단계, 세션마다 최근 메시지 12개를 기억합니다.

### 4. 모델 라우터와 폴백

과부하·시간 초과·한도 초과가 나면 다음 모델로 넘어가고, 실패한 모델은 잠시 건너뜁니다.

`gemini-3.8-flash` → `3.7-flash` → `3.6-flash` → `3.5-flash` → `3.5-flash-lite` → `3.1-flash-lite`

### 5. 설정과 다시 듣기

<img src="docs/assets/settings.png" alt="설정 화면" width="220" align="right">

- 예산, 선호 브랜드, 내 사이즈, 중요도(0~5)를 바꾸면 바로 저장
- 내 질문은 녹음을 재생하고, 답변은 저장된 문장을 기기 음성으로 다시 읽음 (녹음은 웹에서 지원)
- 설정에서 녹음과 기록 삭제
- 서버 TTS(OpenAI)는 키가 있을 때만 사용하고, 없으면 기기 음성

<br clear="right">

## 사용 기술

| 영역 | 기술 |
| --- | --- |
| 앱 | Expo SDK 58 · React Native · expo-router · TypeScript |
| 서버 | FastAPI · Pydantic · Uvicorn |
| 모델 | Gemini (택 인식 · 품질 판정 · 에이전트) · `gemini-embedding-001` |
| 선택 연동 | 네이버 쇼핑 검색 API · OpenAI TTS |
| 저장 | AsyncStorage · IndexedDB(음성 녹음) |

## 아키텍처

```mermaid
flowchart LR
    U([사용자]) -->|톡 · 꾹 · 밀기| APP[Expo 앱]
    APP -->|택 사진| EX[① 택 인식<br>VLM + JSON 스키마]
    EX --> Q[② 품질 판정<br>하이브리드 RAG]
    EX --> PR[③ 최저가<br>품번 일치만]
    KB[(섬유 기준표 25)] --> Q
    Q --> SC[④ 추천 점수<br>코드 계산]
    PR --> SC
    SC -->|출처가 붙은 문장| APP
    APP -->|음성 질문| AG[ReAct 에이전트<br>도구 5종 + 메모리]
    AG --> APP
```

**AI는 인식·판정·도구 선택, 계산은 코드**가 맡습니다.

## 계산식

| 항목 | 점수 |
| --- | --- |
| 품질 | `good` 100 · `fair` 60 · `poor` 20의 평균 (`unknown` 제외) |
| 가격 | 품번이 일치하는 온라인 최저가 이하면 100, 10% 비쌀 때마다 −20 |
| 브랜드 | 선호 브랜드 100, 그 외 50 (설정하지 않으면 제외) |

```
총점 = Σ(항목 점수 × 가중치) ÷ Σ(가중치)
```

- 기본 가중치는 품질 3 · 가격 2 · 브랜드 1
- 정보가 없는 항목은 빼고 남은 가중치로 계산
- **품질을 판단할 수 없으면 총점을 내지 않음**
- 예산과 사이즈는 점수가 아니라 조건으로 따로 안내

> 예: 품질 87, 선호 브랜드 100, 가격 정보 없음 → (87×3 + 100×1) ÷ 4 = **90점**

점수 기준과 가중치는 설계값이며 사용자 실험으로 검증한 값은 아닙니다.

## 신뢰 원칙

> 틀린 정보는 없는 것보다 해롭습니다.

- **추측 금지**: 안 보이는 값은 `null`
- **출처 구분**: 택 · AI 판단 · 코드 계산 · 검색
- **같은 품번만**: 비슷한 상품 가격은 최저가로 말하지 않음
- **이중 확인**: 가격이나 택이 없는데 단정하는 일부 표현은 앱에서 한 번 더 차단

> [!WARNING]
> AI 답변의 오류를 완전히 막지는 못합니다. 시험 중 가격 정보가 없는 옷을 "예산 안"이라고 답한 사례가 있었고, 앱의 차단은 일부 표현만 잡습니다.

## 평가 결과

| 지표 | 결과 | 조건 |
| --- | --- | --- |
| 처리 | **37 / 37** | 택 사진 |
| 인식 정확도 | **99.5%** (221 / 222) | 37장 × 6항목 |
| 인식 응답 시간 | 중앙값 **7.6초** | 여러 모델 혼합, 대화 시간 제외 |

- 6항목: 브랜드 · 품번 · 가격 · 사이즈 · 혼용률 · 제조국
- 정답은 모델 판독 초안을 **한 사람이** 사진과 대조해 만들었으므로 초안의 영향을 받았을 수 있습니다.
- 틀린 1건은 지워진 겉감의 섬유명을 추측한 경우입니다.
- 이 수치는 **택 읽기** 정확도입니다. 품질 판정의 정확도는 정답 데이터가 없어 측정하지 못했습니다.

## 실행 방법

**준비물**: Python, Node.js 22, Gemini API 키

```bash
git clone https://github.com/amuldi/AI_ShoppingPartner_VisuallyImpaired.git
cd AI_ShoppingPartner_VisuallyImpaired
```

루트에 `.env`를 만듭니다. 이 파일은 커밋하지 마세요.

```bash
GEMINI_API_KEY=발급받은_키
# 선택
NAVER_CLIENT_ID=
NAVER_CLIENT_SECRET=
OPENAI_API_KEY=
```

**1. 서버**

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8010
```

**2. 앱** (새 터미널)

```bash
cd app
cp .env.example .env     # 휴대폰에서 접속하면 노트북의 LAN IP로 수정
nvm use                  # Node 22
npm install
npx expo start --web     # 휴대폰은 npx expo start 후 Expo Go로 QR 스캔
```

음성 인식은 웹(Chrome)에서 확인했습니다.

**시연 모드**: 성공한 결과를 `data/cache/`에 저장해 두고 다시 씁니다.

| `MOTI_CACHE_MODE` | 동작 |
| --- | --- |
| `fallback` (기본) | 실제 호출 먼저, 실패하면 저장 결과 |
| `prefer` | 저장 결과 먼저 |
| `off` | 사용하지 않음 (평가용) |

**검사**

```bash
cd app && npx expo lint && npx tsc --noEmit
```

## API

| 경로 | 내용 |
| --- | --- |
| `GET /health` | 모델 배정·가용 상태, 네이버 키·TTS 여부 |
| `POST /api/tags/extract` | 택 사진(`image`, 10MB 이하) → 택 정보와 안내 문장 |
| `POST /api/evaluate` | 택 + 설정 → 품질 등급, 최저가, 추천 점수 |
| `POST /api/chat` | ReAct 쇼핑 에이전트 |
| `DELETE /api/chat/{session_id}` | 대화 메모리 초기화 |
| `GET /api/tts` | 문장 → mp3 (OpenAI 키 필요) |

## 파일 구조

```
.
├── app/                    Expo 앱
│   └── src/
│       ├── app/            화면 (음성 홈 · 설정 · 대화 · 기록)
│       ├── components/     입자 구(Orb) · 음성 버튼 등
│       └── lib/            API · 음성 · 녹음 · 카메라 · 답변 가드
├── backend/                FastAPI 서버
│   ├── app/services/       택 인식 · RAG · 채점 · 에이전트 · 라우터 · 캐시
│   └── scripts/            일괄 인식 · 평가
├── data/                   공개 라벨 사진 · 기준표 · 정답 · 평가 결과
└── docs/assets/            화면 이미지
```

## 한계와 다음 계획

| 지금의 한계 | 다음 계획 |
| --- | --- |
| 실제 저시력 사용자 평가 없음 | 사용자 평가 |
| 휴대폰 화면 낭독기 시험 안 함 | VoiceOver · TalkBack 점검 |
| 음성 인식·녹음은 웹 중심 | 휴대폰 음성 인식 |
| 1인 검증, 모델 비교 없음 | 교차 검증 · 모델 비교 |
| AI 답변 오류 가능 | 서버 검증 규칙 강화 |
| 네이버 최저가·OpenAI TTS는 코드만 있고 키 미연결 | 연동 검증 |

> [!NOTE]
> 사진은 분석을 위해 Gemini API로 전송됩니다. 브라우저 음성 인식은 음성이 외부 서버에서 처리될 수 있습니다.

## 데이터 출처

| 자료 | 공개 여부 |
| --- | --- |
| Wikimedia Commons 라벨 사진 14장 | 포함. 작성자와 라이선스는 [`sources.json`](data/tags/commons/sources.json) |
| 웹에서 모은 한국어 택 23장, 의류 사진 4장 | 저작권 때문에 **미포함** (출처 목록만) |

따라서 이 저장소만으로는 37장 전체 평가를 그대로 재현할 수 없습니다. 자세한 내용은 [`data/README.md`](data/README.md)를 참고하세요.
