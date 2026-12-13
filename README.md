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
| **말로 하는 비교** | 도구 8종을 고르는 ReAct 에이전트와 대화 메모리 |

## 빠른 실행 (3분)

> 이 저장소 전체가 기말 제출물 **LLMfinal**입니다. 코드는 `backend/`·`app/`, 데이터는 `data/`, 보고서는 `report/`, 발표 자료는 `presentation/`에 있습니다.

```bash
git clone https://github.com/amuldi/AI_ShoppingPartner_VisuallyImpaired.git
cd AI_ShoppingPartner_VisuallyImpaired
cp .env.example .env                       # GEMINI_API_KEY 를 채웁니다 (https://aistudio.google.com/apikey)
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8010
```

브라우저에서 **http://localhost:8010** 을 열면 앱이 실행됩니다(웹 빌드 `app/dist`가 포함되어 있어 서버만 켜면 됩니다). 준비물은 Python 3.13과 Gemini API 키입니다.
평가 재현·휴대폰 시연 등 자세한 절차는 [실행 방법](#실행-방법)에, 전체 설명은 아래 목차에 있습니다.

| 보고 싶은 것 | 위치 |
| --- | --- |
| 최종 보고서 | [`report/`](report) |
| 발표 자료·대본 | [`presentation/`](presentation) |
| 데이터(택 사진 130장 · 합성 택 130장 · 정답 · 평가 결과) | [`data/`](data) |
| 모델 비교(Gemini · Qwen) | [`data/results/model_comparison.md`](data/results/model_comparison.md) |

## 목차

1. [개발 목적](#개발-목적)
2. [사용 방법](#사용-방법)
3. [주요 기능](#주요-기능)
4. [사용 기술](#사용-기술)
5. [아키텍처](#아키텍처)
6. [데이터 흐름](#데이터-흐름)
7. [데이터 구조](#데이터-구조)
8. [계산식](#계산식)
9. [신뢰 원칙](#신뢰-원칙)
10. [평가 결과](#평가-결과)
11. [문제와 해결](#문제와-해결)
12. [실행 방법](#실행-방법)
13. [API](#api)
14. [파일 구조](#파일-구조)
15. [한계와 다음 계획](#한계와-다음-계획)
16. [데이터 출처](#데이터-출처)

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

### 4. 모델: Gemini로 확정 (Qwen 비교 포함)

처음에는 Gemini API로 만들었고, 상용 API 없이 되는지 보려고 엘리스 GPU에서 로컬 Qwen 4종을 같은 조건으로 비교했습니다.
정확도(37장 기준 Gemini 93% · Qwen3.5-4B 82%)와 재현성(API 키만 있으면 다시 돌릴 수 있음)을 보고 **최종 모델을 Gemini로 정했습니다.**
택 판독·품질 판정·대화·임베딩 모두 Gemini(`gemini-3.8-flash`, 임베딩 `gemini-embedding-001`)를 쓰고, 과부하나 한도 초과 때는 `3.7 → 3.6 → 3.5 → 3.5 Flash-Lite → 3.1 Flash-Lite`로 넘어갑니다.
Qwen 경로는 코드에 남겨 두어 환경변수로 다시 돌릴 수 있습니다. 자세한 수치는 [`data/results/model_comparison.md`](data/results/model_comparison.md)에 있습니다.

| 모델 | 택 판독 (처음 37장) | 합성 택 130장 | 대화 도구 선택 |
| --- | --- | --- | --- |
| **Gemini** (채택) | **93%** | **99.4%** | 9/10 |
| Qwen3.5-4B (로컬) | 82% | 93.2% (보정 전) | 10/10 |
| Qwen3.5-9B | 85% | — | 2/10 (생각 모드 9/10) |
| Qwen3-VL-8B | 반복 출력으로 실패 | — | 5/10 |
| Qwen2.5-VL-7B | 32% | — | 도구 호출 미지원 |

같은 37장·같은 채점 규칙으로 다시 센 값입니다. 정답 초안이 예전 Gemini 판독에서 시작해, 그때 쓴 Gemini 3.8 Flash는 이 37장에서 100%였습니다(유리한 비교).

> AI 답변의 오류를 완전히 막지는 못합니다. 시험 중 가격 정보가 없는 옷을 "예산 안"이라고 답한 사례가 있었고, 앱의 차단은 일부 표현만 잡습니다.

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
| 모델 | Google Gemini (택 인식 · 품질 판정 · 에이전트, 기본 `gemini-3.8-flash` + 대체 모델) · `gemini-embedding-001` (기준표 검색). 선택: 로컬 Qwen3.5-4B (Ollama) |
| 선택 연동 | 네이버 쇼핑 검색 API · OpenAI TTS |
| 저장 | AsyncStorage · IndexedDB(음성 녹음) |

## 아키텍처

### 전체 구성

```mermaid
flowchart TB
    subgraph APP["앱 · Expo"]
        UI["음성 홈 · 설정<br>app/src/app"]
        IO["카메라 · 녹음 · 음성 안내<br>webcam · recorder · speech"]
        GD["답변 가드<br>guard"]
        ST[("AsyncStorage<br>설정 · 본 옷")]
        VL[("IndexedDB<br>질문 녹음 · 답변")]
    end
    subgraph SV["서버 · FastAPI"]
        API["main.py<br>API"]
        EX["tag_extractor"]
        QL["quality + knowledge"]
        PS["naver_shop"]
        SC["scoring"]
        AG["agent"]
        RT["llm_router + llm<br>재시도"]
        CA[("data/cache")]
        SM[("세션 메모리")]
    end
    subgraph EXT["외부"]
        GM["Google Gemini API<br>Flash · Embedding"]
        NV["네이버 쇼핑<br>(키 필요)"]
        TT["OpenAI TTS<br>(키 필요)"]
    end
    UI --- IO
    UI --- ST
    UI --- VL
    UI -->|HTTP| API
    API --> EX & QL & PS & SC & AG
    EX & QL & AG --> RT --> GM
    PS -.-> NV
    API -.-> TT
    API --- CA
    AG --- SM
    API -->|응답| GD --> IO
```

| 계층 | 맡는 일 | 맡지 않는 일 |
| --- | --- | --- |
| 앱 | 입력, 음성 안내, 개인 설정과 기록, 답변 필터 | 모델 호출, API 키 보관 |
| 서버 | 판독, 검색, 점수 계산, 대화, 폴백, 캐시 | 질문 녹음 저장 |
| 모델 | 이미지 이해, 등급 판정, 도구 선택, 문장 작성 | 추천 점수 계산 |

### 모듈 역할

| 모듈 | 역할 |
| --- | --- |
| [`tag_extractor`](backend/app/services/tag_extractor.py) | 사진 회전 보정, 긴 변 1600px 축소, 구조화 판독 |
| [`tag_summary`](backend/app/services/tag_summary.py) | 택 정보를 안내 문장으로 조립 |
| [`knowledge`](backend/app/services/knowledge.py) | 기준표 하이브리드 검색, 임베딩 색인 |
| [`quality`](backend/app/services/quality.py) | 옷 종류 추정, 근거 기반 등급 판정 |
| [`naver_shop`](backend/app/services/naver_shop.py) | 품번 일치 최저가 검색 |
| [`scoring`](backend/app/services/scoring.py) | 점수와 출처가 붙은 안내 문장 |
| [`agent`](backend/app/services/agent.py) | 도구 호출 반복과 대화 메모리 |
| [`llm_router`](backend/app/services/llm_router.py) · [`llm`](backend/app/services/llm.py) · [`gemini`](backend/app/services/gemini.py) · [`qwen`](backend/app/services/qwen.py) | 작업별 모델 배정, 재시도와 대체 모델, JSON 스키마 강제. 모델 이름이 `gemini-`로 시작하면 Gemini, 아니면 Ollama(Qwen) |
| [`cache`](backend/app/services/cache.py) | 성공 결과 저장과 재사용 |
| [`tts`](backend/app/services/tts.py) | 서버 음성 합성 |

## 데이터 흐름

### 1. 택 촬영부터 점수까지

```mermaid
sequenceDiagram
    autonumber
    actor U as 사용자
    participant A as 앱
    participant S as 서버
    participant M as Gemini
    U->>A: 화면 톡 (촬영)
    A->>S: POST /api/tags/extract (사진)
    S->>M: 사진 + 판독 규칙 + 스키마
    M-->>S: TagInfo JSON
    S-->>A: 택 정보 + 안내 문장
    A-->>U: 음성으로 읽기
    A->>S: POST /api/evaluate (택 + 설정)
    par 품질 판정
        S->>S: 기준표 하이브리드 검색
        S->>M: 택 + 기준 문서
        M-->>S: 항목별 등급 + 근거 id
    and 가격 검색
        S->>S: 품번 일치 최저가 (키가 있을 때)
    end
    S->>S: 코드가 점수 계산
    S-->>A: 점수 + 출처가 붙은 문장
    A-->>U: 음성 안내
```

### 2. 음성 질문

```mermaid
sequenceDiagram
    autonumber
    actor U as 사용자
    participant A as 앱
    participant S as 서버 에이전트
    participant M as Gemini
    U->>A: 꾹 누르고 말하기
    A->>A: 녹음 + 브라우저 음성 인식
    A->>S: POST /api/chat (인식한 글, 현재 택, 본 옷, 설정)
    loop 최대 4단계
        S->>M: 대화 메모리 + 현재 상태 + 도구 목록
        M-->>S: 도구 호출 또는 답변
        S->>S: 도구를 코드로 실행
    end
    S-->>A: 답변 + 사용한 도구
    A->>A: 답변 가드
    A-->>U: 음성 안내
    A->>A: 녹음과 답변 저장
```

녹음 파일은 서버로 보내지 않고 브라우저에 저장합니다. 서버에는 인식한 글이 전달됩니다.

### 3. 품질 판정 RAG

```mermaid
flowchart LR
    T[TagInfo] --> G[옷 종류 추정<br>충전재 · 품명]
    T --> F[섬유 목록]
    G & F --> Q[검색 질의]
    Q --> H[코사인 유사도<br>+ 일치 가산 0.25]
    KB[(기준표 25)] --> H
    H --> D[관련 문서 + 일반 규칙]
    D --> L[LLM 등급 + 근거 id]
    L --> V{검색된 문서를<br>인용했는가}
    V -->|예| OK[등급 사용]
    V -->|아니오| UK[unknown]
```

임베딩 호출이 실패하면 섬유·옷 종류 일치만으로 문서를 고릅니다.

### 4. 모델 호출과 폴백

```mermaid
flowchart LR
    R[요청] --> C{Gemini 호출<br>제한 30초}
    C -->|성공| OK[결과]
    C -->|429 · 503 · 504 · 시간 초과| RE[같은 모델 한 번 재시도]
    RE -->|실패| NX[다음 Gemini 모델<br>3.8 → 3.7 → 3.6 → 3.5 → lite]
    NX -->|모두 실패| ER[음성 안내]
    ER -.->|저장된 결과가 있으면| CA[결과 캐시]
```

구조화 출력(택 판독·품질 판정)은 Gemini의 `response_schema`(Qwen이면 Ollama의 JSON 스키마 문법 제약)로 강제합니다. 과부하로 실패한 모델은 5~60분 동안 건너뛰고, 실제로 응답한 모델 이름을 결과 `meta.model`에 남깁니다.
 작은 모델(Qwen)의 반복 출력을 막으려고
모든 필드를 required(null 허용)로 바꾸고, 목록 길이와 출력 토큰(1,200)에 상한을 둡니다.

## 데이터 구조

| 구조 | 주요 필드 |
| --- | --- |
| `TagInfo` | `readability`, `brand`, `product_name`, `product_code`, `size`, `price`, `composition[]`, `care[]`, `warnings[]`, `country_of_origin`, `uncertain_fields[]` |
| `QualityJudgment` | `grades[]` = `criterion`, `grade`, `reason`, `evidence[]` |
| `Prefs` | `budget_krw`, `weights`(0~5), `preferred_brands[]`, `my_sizes[]` |
| 평가 응답 | `score`, `quality`, `price`, `speech[]`, `cached`, `latency_s` |
| 대화 응답 | `reply`, `speech[]`, `tools_used[]`, `model`, `latency_s` |

정의는 [`backend/app/schemas.py`](backend/app/schemas.py)에 있습니다.

| 자료 | 저장 위치 | 지우는 방법 |
| --- | --- | --- |
| 설정, 본 옷 목록 | 기기 AsyncStorage | 설정에서 수정 · 기록 삭제 |
| 질문 녹음 | 브라우저 IndexedDB | 설정 화면 |
| 대화 메모리 (최근 12개 메시지) | 서버 메모리 | 대화 초기화 API, 서버 종료 |
| 판독 · 품질 · 최저가 결과 | `data/cache/` | 파일 삭제 |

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

모든 수치는 이 저장소의 데이터로 다시 구할 수 있습니다 (`backend/scripts/run_extract.py` → `eval_extract.py`, `eval_synthetic.py`).

| 지표 | 결과 | 조건 |
| --- | --- | --- |
| 처리 | **130 / 130** | 실제 택 사진 (한국어 택 112 · 해외 라벨 18) |
| 인식 정확도 | **93%** (6항목 평균) | 130장 × 6항목, Gemini |
| 합성 택 인식 | **99.4%** (125/130장 전부 일치) | 합성 택 130장, 정답은 그릴 때 쓴 값 |
| 대화 도구 선택 | 9 / 10 (2회 측정 모두) | 질문 10개, 첫 단계 도구. 틀린 문항은 회차마다 다름 |
| 종합 점검 | 통과 | 채팅 12 · 택 3장 · 평가 · 옷 분석 2 · 음성 5. 3번 점검해 통과(채팅 평균 1.4~2.9초) |
| 인식 응답 시간 | 중앙값 **5.6초** | 호출 속도 조절·대체 모델 전환 포함 |
| 채팅 응답 시간 | 중앙값 **2.0초** · 최대 5.3초 | 30건 반복(`scripts/bench_latency.py`), 30초 초과 0건 |
| 품질 판정 일관성 | **85%** (34 / 40) | 10벌 × 3회 반복 |

- 6항목: 브랜드 · 품번 · 가격 · 사이즈 · 혼용률 · 제조국
- 사진 130장을 판독한 모델은 `gemini-3.5-flash-lite` 66장, `gemini-3.1-flash-lite` 52장, Flash 계열 12장입니다. 측정한 날 Flash가 과부하와 무료 한도 초과로 막혀 Flash-Lite가 대신 답했습니다.
- 정답은 처음 37장을 사람이 사진과 대조해 만들었고, 늘린 93장은 **Claude가 사진을 보고 적은 것**입니다. 모델과 어긋난 항목은 사진과 다시 대조해 정답이 틀린 7건을 고쳤고, 마지막으로 어긋난 항목 전체를 한 번 더 대조해 7건을 더 고쳤습니다(라벨에 품번·사이즈·브랜드가 있는데 비워 둔 것 5건, 성분 오기 2건). 어긋나지 않은 항목은 무작위 12장(72개 항목)을 뽑아 확인했고 정답 오류는 0건이었습니다. 라벨에 사이즈 표기가 둘 이상인 4장은 둘 다 정답으로 인정합니다. 재대조는 어긋난 항목만 했으므로 모델에 유리하게 기울 수 있고 사람의 교차 검증은 아직 없습니다.
- 브랜드는 글자 그대로 비교해 `콜롬비아`처럼 한글로 옮긴 표기는 틀린 것으로 셉니다.
- 이 수치는 **택 읽기** 정확도입니다. 품질 판정의 정확도는 정답 데이터가 없어 측정하지 못했습니다.

### 항목별 결과

| 항목 | 일치 | 비고 |
| --- | --- | --- |
| 브랜드 | 105 / 130 (81%) | 한글 표기(`콜롬비아`)를 오답으로 세는 엄격한 채점. **표기 허용 시 115 / 130 (88%)** (전체 평균 94.6%). 정답이 null인데 지어낸 경우도 오답 |
| 품번 | 117 / 130 (90%) | 바코드·인증번호를 품번으로 읽은 경우가 대부분의 오답 |
| 가격 | 130 / 130 (100%) | 가격택은 3장뿐, 나머지는 가격 없음 |
| 사이즈 | 125 / 130 (96%) | |
| 혼용률 | 122 / 130 (94%) | 충전재 동물 종류(거위·오리) 혼동이 남음 |
| 제조국 | 129 / 130 (99%) | |

값이 없는 항목을 비워 둔 것도 일치로 셉니다. 특히 가격은 값이 있는 사진이 적어 정확하다고 단정할 수 없습니다.

### 품질 판정 일관성

옷 10벌을 3회씩 판정했을 때(`scripts/run_quality.py`) 세 번 모두 같은 항목은 **85%**(34 / 40)였습니다. 달라진 6개 항목은 모두 한 단계 차이(good↔fair, fair↔poor, unknown↔fair)였고, 응답은 `gemini-3.5-flash-lite`가 했습니다.
예전 구성(5벌, 이전 Gemini 모델)의 60%(12 / 20)는 `data/results/gemini_archive/`에 남겨 두었습니다. 표본이 작고 정답 등급이 없어 **정확도는 아직 측정하지 못했습니다.**

## 문제와 해결

| 문제 | 대응 |
| --- | --- |
| 흐린 사진이 직전 옷 정보를 덮어씀 | 읽지 못한 사진은 현재 옷을 바꾸지 않음 |
| 긴 대기 중 아무 소리가 없음 | 주기적인 음성 안내와 취소 |
| 컴퓨터에서 카메라 대신 파일 창이 열림 | 웹캠 촬영 화면 |
| 가격이 없는데 "예산 안"이라고 답함 | 앱 답변 가드와 서버 규칙 보강 (완전 차단은 아님) |
| Gemini Flash 과부하(503)·시간 초과(504) | 다음 모델로 자동 전환, 실패 모델 잠시 건너뜀, 결과 캐시 |

## 실행 방법

**준비물**: Python 3.13, Node.js 22, Gemini API 키 ([Google AI Studio](https://aistudio.google.com/apikey)에서 발급)

```bash
git clone https://github.com/amuldi/AI_ShoppingPartner_VisuallyImpaired.git
cd AI_ShoppingPartner_VisuallyImpaired          # 이 저장소 전체가 LLMfinal 제출물입니다
cp .env.example .env                                  # GEMINI_API_KEY 를 채웁니다. 이 파일은 커밋하지 마세요
```

`.env`에는 `GEMINI_API_KEY`가 필요합니다. 상품 검색용 `SERPAPI_KEY`(또는 `NAVER_*`)는 선택입니다.
GPU 서버 없이 키 하나로 전체 기능이 동작합니다.

**(선택) 로컬 Qwen으로 바꿔 쓰기**: 처음에 시도했던 방식입니다. Ollama에 `qwen3.5:4b`, `qwen3-embedding:0.6b`를 받고
`MOTI_MODEL_TAG_EXTRACT=qwen3.5:4b MOTI_MODEL_QUALITY_JUDGE=qwen3.5:4b MOTI_MODEL_CHAT_AGENT=qwen3.5:4b MOTI_EMBED_MODEL=qwen3-embedding:0.6b`처럼 환경변수를 줍니다.
원격 GPU는 `ELICE_HOST=<호스트> ELICE_PORT=<포트> bash backend/scripts/elice_tunnel.sh`로 연결합니다(127.0.0.1:11435).

**1. 서버**

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8010
curl -s localhost:8010/health   # available 의 모델이 모두 true인지 확인
```

서버만 켜도 `http://localhost:8010`에서 앱이 열립니다. 웹 빌드(`app/dist`, 사설 IP 없이 서버와 같은 주소를 사용)를 저장소에 포함했기 때문입니다.
코드를 고치며 개발할 때만 아래 2번으로 앱 개발 서버를 따로 켭니다.

**2. 앱 개발 서버 (선택)** (새 터미널)

```bash
cd app
cp .env.example .env     # 휴대폰에서 접속하면 노트북의 LAN IP로 수정
nvm use                  # Node 22
npm install
npx expo start --web     # 휴대폰은 npx expo start 후 Expo Go로 QR 스캔
```

음성 인식은 웹(Chrome)에서 확인했습니다.

**휴대폰 시연 (발표용 임시 HTTPS 주소)**

휴대폰 브라우저는 HTTPS가 아니면 카메라·마이크를 막으므로, Cloudflare 임시 터널로 주소를 만든다(`brew install cloudflared`, 계정 불필요).

```bash
bash backend/scripts/phone_demo.sh          # 키 확인 → 웹 빌드 → 서버 → 임시 주소 + QR코드
bash backend/scripts/phone_demo.sh --build  # 앱 코드를 고친 뒤 웹 빌드를 다시 만들 때
```

터미널의 QR을 휴대폰으로 찍으면 `https://….trycloudflare.com`에서 앱이 열린다(Android Chrome · iPhone Safari).
서버가 웹 빌드(`app/dist`)와 API를 같은 주소로 제공한다. Ctrl+C로 끄면 주소가 사라지고, 켤 때마다 주소가 바뀐다.
켜 둔 동안은 주소를 아는 누구나 접속할 수 있으니 시연이 끝나면 끈다. 로그는 `backend/.phone_demo/`.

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

**평가·데이터**

| 한계 | 다음 계획 |
| --- | --- |
| 정답 130장 중 93장은 Claude가 사진을 보고 작성했고, 사람의 교차 검증이 없음. 모델과 어긋난 항목만 다시 대조(정답 오류 14건 수정)해 모델에 유리하게 기울 수 있음 | 두 사람 이상이 모델 결과를 보지 않고 정답 작성 |
| 응답 모델이 섞임: 130장 중 118장은 Flash-Lite가 판독 (Flash 94.4% · Flash-Lite 93.2%, 12장 대 118장이라 단정 불가). Flash는 무료 등급이 모델당 하루 20회라 전체 재측정 못 함 | 유료 등급에서 Flash로 130장 재측정 |
| 브랜드 81%: 한글 표기(`콜롬비아`)를 오답으로 세는 엄격한 채점이 포함됨. 가격은 값이 있는 사진이 3장뿐이라 100%를 정확하다고 단정할 수 없음 | 가격택 데이터 확대, 브랜드 표기 별칭 채점 |
| 거위·오리 같은 충전재 동물 종류와 바코드·인증번호를 품번으로 읽는 오류가 남음 | 한글 라벨 우선 규칙 강화, 오픈 모델 LoRA 미세조정 |
| 품질 판정은 정답 등급이 없어 정확도를 못 쟀고, 일관성만 측정(10벌×3회, 85%) | 정답 등급 작성 후 정확도 측정 |
| Qwen 비교의 합성 택 수치(93.2%)는 보정 전 값이고, 보정 후 재측정을 못 함 | GPU 서버에서 재측정 |
| 실제 저시력 사용자 평가 없음, 휴대폰 화면 낭독기 시험 안 함 | 사용자 평가, VoiceOver · TalkBack 점검 |

**동작·운영**

| 한계 | 다음 계획 |
| --- | --- |
| 무료 API 한도(429) 대기로 답이 느려질 수 있음. 한 번은 채팅 1건이 70초 걸렸고, 대기 6초 상한·전체 45초 예산·즉시 대체 모델 전환으로 완화함(수정 후 30건 반복: 중앙값 2.0초·최대 5.3초). 무료 한도가 바뀌면 달라질 수 있음 | 유료 등급 · 호출 속도 조절(`MOTI_GEMINI_RPM`) |
| AI 답변 오류 가능. 앱 필터는 정해진 표현만 막고, 내부 점검 문구 필터도 알려진 문구만 잡음 | 서버에서 가격·소재 주장을 데이터와 대조 |
| 사진과 질문이 Google Gemini API로 전송됨 | 동의 절차·보관 정책, 필요하면 로컬 모델(Qwen) 경로 사용 |
| 음성 인식·녹음은 웹(Chrome) 중심이고 브라우저 음성 인식은 외부에서 처리될 수 있음 | 휴대폰 음성 인식 |
| 네이버 최저가·OpenAI TTS는 코드만 있고 키 미연결 (가격 검색은 SerpAPI, 음성은 Edge TTS 사용) | 연동 검증 |

> [!NOTE]
> 사진과 질문은 분석을 위해 Google Gemini API로 전송됩니다. 실제 서비스에는 동의 절차와 보관 정책이 필요합니다. 브라우저 음성 인식은 음성이 외부 서버에서 처리될 수 있습니다.

## 데이터 출처

| 자료 | 장수 | 공개 여부 |
| --- | ---: | --- |
| Wikimedia Commons 라벨 사진 | 18 | 포함. 작성자와 라이선스는 [`sources.json`](data/tags/commons/sources.json) |
| 웹에서 모은 한국어 택 사진 | 112 | 포함. 저작권이 있는 사진이며 **수업 제출·평가용**입니다. 출처 주소는 [`sources.json`](data/tags/web_ko/sources.json) |
| 데모 가격택·옷 사진 | 2 + 옷 사진 | 포함 |
| 합성 택 (코드로 생성) | 130 | 포함. `backend/scripts/gen_synthetic_tags.py`로 다시 만들 수 있음 |

실제 택 130장과 정답(`data/labels/tags.json`), 합성 택 130장, 측정 결과 원본(`data/results/`)이 모두 들어 있어 평가를 다시 돌릴 수 있습니다. 자세한 내용은 [`data/README.md`](data/README.md)를 참고하세요.
