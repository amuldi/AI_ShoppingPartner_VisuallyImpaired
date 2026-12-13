// backend/app/schemas.py 의 TagInfo와 같은 구조
export type Fiber = { fiber: string; percent: number | null };
export type CompositionPart = { part: string; fibers: Fiber[] };
export type BodySize = {
  chest_cm: number | null;
  waist_cm: number | null;
  hip_cm: number | null;
  height_cm: number | null;
};

export type TagInfo = {
  label_types: string[];
  readability: 'good' | 'partial' | 'poor';
  brand: string | null;
  product_name: string | null;
  product_code: string | null;
  color: string | null;
  size: { label: string | null; body: BodySize | null } | null;
  price: { amount_krw: number | null; original_krw: number | null; raw_text: string | null } | null;
  composition: CompositionPart[];
  care: { category: string; instruction: string }[];
  warnings: string[];
  country_of_origin: string | null;
  manufacture_date: string | null;
  uncertain_fields: string[];
};

export type ExtractResponse = {
  tag: TagInfo;
  speech: string[];
  meta: { model: string; latency_s: number; cached?: boolean };
};

// ───── 평가 (/api/evaluate) ─────
export type Weights = { quality: number; price: number; brand: number };
export type Prefs = {
  budget_krw: number | null;
  weights: Weights;
  preferred_brands: string[];
  my_sizes: string[];
};

/** 안내 문장의 출처: 택에 적힌 사실 / AI 판단 / 코드 계산 / 검색 결과 */
export type LineSource = 'tag' | 'ai' | 'calc' | 'search';
export type Line = { text: string; source: LineSource; kind: 'headline' | 'pro' | 'con' | 'info' };

export type PriceMatch = { title: string; mall: string; price_krw: number; link: string | null };

export type EvaluateResponse = {
  score: {
    total: number | null;
    parts: { quality: number | null; price: number | null; brand: number | null };
    within_budget: boolean | null;
    size_match: boolean | null;
    lines: Line[];
  };
  quality: { available: boolean; garment_type: string };
  price: { status: 'ok' | 'similar' | 'not_found' | 'no_code' | 'no_key' | 'error' | 'skipped'; lowest: PriceMatch | null };
  speech: string[];
  cached?: boolean;
  latency_s: number;
};

/** 이번 쇼핑에서 본 옷 (기기에 저장) */
export type HistoryItem = {
  id: string;
  at: number;
  title: string;
  price_krw: number | null;
  total: number | null;
  within_budget: boolean | null;
  lowest: PriceMatch | null;
  speech: string[];
};

// ───── 영구 저장되는 사용자 체형·취향 프로필 ─────
export type UserProfile = {
  onboarded: boolean;
  height_cm: number | null;
  weight_kg: number | null;
  body_type: string | null;
  preferred_styles: string[];
  preferred_fabrics: string[];
  avoid_notes: string[];
  summary: string | null;
};

export type StyleSignal = {
  query: string;
  style: string;
  at: number;
};

export type ProfileUpdateProposal = {
  action: 'saved' | 'propose' | 'dismissed';
  profile: UserProfile | null;
  reason: string | null;
};

// ───── 대화형 쇼핑 에이전트 (/api/chat) ─────
export type ToolTrace = { tool: string; label: string; summary: string };

export type ChatResponse = {
  reply: string;
  speech: string[];
  tools_used: ToolTrace[];
  profile_update?: ProfileUpdateProposal | null;
  detected_style?: string | null;
  model: string;
  latency_s: number;
};

export type ChatMessage = {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  speech?: string[];
  tools_used?: ToolTrace[];
};

export type CurrentGarment = {
  tag: TagInfo;
  evaluation: EvaluateResponse | null;
};
