"""택 사진에서 뽑아낼 정보의 구조 (Gemini Structured Output 스키마).

원칙: 사진에 보이는 것만 적는다. 보이지 않거나 읽을 수 없으면 null.
가격·치수는 숫자로 정규화해서 이후 단계(치수 비교, 가격 비교)에서 코드가 계산한다.
"""
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class LabelType(str, Enum):
    price_tag = "price_tag"  # 가격택(행택)
    size_label = "size_label"  # 호칭·신체치수 라벨
    composition_label = "composition_label"  # 섬유 조성(혼용률) 라벨
    care_label = "care_label"  # 세탁·취급주의 라벨
    brand_label = "brand_label"  # 브랜드 라벨
    other = "other"


class Readability(str, Enum):
    good = "good"  # 대부분 또렷하게 읽힘
    partial = "partial"  # 일부만 읽힘
    poor = "poor"  # 거의 읽을 수 없음


class Fiber(BaseModel):
    fiber: str = Field(description="섬유 이름. 한국어 표준명으로 (예: 면, 폴리에스터, 나일론, 울, 아크릴, 폴리우레탄, 레이온, 거위솜털, 오리깃털)")
    percent: Optional[float] = Field(None, description="혼용률(%). 숫자만")


class CompositionPart(BaseModel):
    part: str = Field(description="부위. 겉감/안감/충전재/배색/주머니감/본체 등. 부위 구분이 없으면 '본체'")
    fibers: list[Fiber]


class BodySize(BaseModel):
    chest_cm: Optional[float] = Field(None, description="가슴둘레(cm)")
    waist_cm: Optional[float] = Field(None, description="허리둘레(cm)")
    hip_cm: Optional[float] = Field(None, description="엉덩이둘레(cm)")
    height_cm: Optional[float] = Field(None, description="키/신장(cm)")


class SizeInfo(BaseModel):
    label: Optional[str] = Field(None, description="택에 적힌 호칭 그대로 (예: '100(L)', '95', 'M', '30', '110(2XL)')")
    body: Optional[BodySize] = Field(None, description="'신체치수'로 적힌 값. 옷의 실측이 아니라 입는 사람의 몸 치수")


class PriceInfo(BaseModel):
    amount_krw: Optional[int] = Field(None, description="현재 판매가(원). 숫자만")
    original_krw: Optional[int] = Field(None, description="할인 전 정가가 따로 있으면(원)")
    raw_text: Optional[str] = Field(None, description="가격 표기 원문")


class OtherPriceTag(BaseModel):
    """한 사진에 가격택이 여러 장 겹쳐 보일 때, 본문으로 읽은 택 말고 나머지 택. 한 택 안의 값끼리만 적는다."""
    position: Optional[str] = Field(None, description="사진에서의 위치 (왼쪽/오른쪽/위/아래)")
    size_label: Optional[str] = Field(None, description="그 택에 적힌 사이즈 호칭")
    amount_krw: Optional[int] = Field(None, description="그 택의 현재 판매가(원)")
    original_krw: Optional[int] = Field(None, description="그 택의 정가(원). 없으면 null")
    product_code: Optional[str] = Field(None, description="그 택의 품번")


class CareInstruction(BaseModel):
    category: str = Field(description="wash/bleach/dry/iron/dryclean/other 중 하나")
    instruction: str = Field(description="쉬운 한국어 설명 (예: '30도 이하 물세탁', '표백제 사용 금지', '드라이클리닝 가능')")


class TagInfo(BaseModel):
    label_types: list[LabelType] = Field(description="사진에 보이는 택의 종류(여러 개 가능)")
    readability: Readability
    brand: Optional[str] = None
    product_name: Optional[str] = Field(None, description="품명 (예: '솜털 재킷', 'MARVIN SHIRT L/S')")
    product_code: Optional[str] = Field(None, description="품번/STYLE NO 원문 그대로")
    color: Optional[str] = Field(None, description="택에 적힌 색상명 그대로")
    size: Optional[SizeInfo] = None
    price: Optional[PriceInfo] = None
    composition: list[CompositionPart] = Field(default_factory=list)
    care: list[CareInstruction] = Field(default_factory=list, description="세탁 기호와 문구에서 읽은 관리 방법")
    warnings: list[str] = Field(default_factory=list, description="취급 주의 문구 중 구매 판단에 중요한 것만 짧게 (예: '단독 세탁', '물빠짐 주의')")
    country_of_origin: Optional[str] = Field(None, description="제조국")
    manufacture_date: Optional[str] = Field(None, description="제조연월 (예: '2023-07')")
    other_price_tags: list[OtherPriceTag] = Field(default_factory=list, description="가격택이 2장 이상 겹쳐 보일 때 본문(맨 앞·왼쪽 택) 외의 택들. 한 장이면 빈 목록", max_length=3)
    uncertain_fields: list[str] = Field(default_factory=list, description="일부만 보이거나 확신이 낮은 필드 이름")


# ───────────────────────── 품질 판정 (RAG + LLM 등급) ─────────────────────────

class GarmentType(str, Enum):
    padding = "패딩"
    coat = "코트"
    knit = "니트"
    shirt = "셔츠"
    tshirt = "티셔츠"
    pants = "바지"
    sports = "운동복"
    dress = "원피스"
    other = "기타"


class Criterion(str, Enum):
    durability = "durability"  # 내구성·보풀·형태 유지
    care = "care"  # 관리 편의
    comfort = "comfort"  # 착용감
    fitness = "fitness"  # 옷 종류에 맞는 핵심 기능 (패딩=보온, 운동복=속건 등)


class Grade(str, Enum):
    good = "good"
    fair = "fair"
    poor = "poor"
    unknown = "unknown"  # 기준표나 택 정보로 판단할 수 없음


class CriterionGrade(BaseModel):
    criterion: Criterion
    grade: Grade
    reason: str = Field(description="판정 근거 한 문장. 쉬운 한국어, '~합니다'체. 택의 혼용률 외 숫자는 쓰지 않는다")
    evidence: list[str] = Field(default_factory=list, description="근거로 쓴 기준 문서 id")


class QualityJudgment(BaseModel):
    """LLM 출력: 점수가 아니라 항목별 등급과 근거만."""
    grades: list[CriterionGrade]


# ───────────────────────── 사용자 설정 / 평가 요청 ─────────────────────────

class Weights(BaseModel):
    quality: int = Field(3, ge=0, le=5)
    price: int = Field(2, ge=0, le=5)
    brand: int = Field(1, ge=0, le=5)


class Prefs(BaseModel):
    budget_krw: Optional[int] = Field(None, ge=0)
    weights: Weights = Field(default_factory=Weights)
    preferred_brands: list[str] = Field(default_factory=list)
    my_sizes: list[str] = Field(default_factory=list, description="내 사이즈 호칭 (예: '100', 'L')")


class EvaluateRequest(BaseModel):
    tag: TagInfo
    prefs: Prefs = Field(default_factory=Prefs)
    garment_type: Optional[GarmentType] = None
    search_price: bool = True


# ───────────────────────── 대화형 쇼핑 에이전트 (ReAct + 메모리 + 취향 프로필) ─────────────────────────

class UserProfile(BaseModel):
    onboarded: bool = False
    height_cm: Optional[int] = None
    weight_kg: Optional[int] = None
    body_type: Optional[str] = None
    preferred_styles: list[str] = Field(default_factory=list)
    preferred_fabrics: list[str] = Field(default_factory=list)
    avoid_notes: list[str] = Field(default_factory=list)
    summary: Optional[str] = None


class StyleSignal(BaseModel):
    query: str
    style: str
    at: Optional[int] = None


class ProfileUpdateProposal(BaseModel):
    action: str  # "saved" | "propose" | "dismissed"
    profile: Optional[UserProfile] = None
    reason: Optional[str] = None


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=600)
    prefs: Prefs = Field(default_factory=Prefs)
    current_tag: Optional[TagInfo] = None
    current_evaluation: Optional[dict] = None
    history: list[dict] = Field(default_factory=list, description="앱에 저장된 '본 옷' 목록")
    user_profile: Optional[UserProfile] = None
    style_signals: list[StyleSignal] = Field(default_factory=list, description="최근 사용자가 찾은 스타일 기록")
    pending_profile_update: Optional[UserProfile] = None


class ToolTrace(BaseModel):
    tool: str
    label: str
    summary: str


class ChatResponse(BaseModel):
    reply: str
    speech: list[str]
    tools_used: list[ToolTrace] = Field(default_factory=list)
    profile_update: Optional[ProfileUpdateProposal] = None
    detected_style: Optional[str] = None
    model: str
    latency_s: float
