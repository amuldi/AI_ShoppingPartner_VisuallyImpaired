// AI 답변 중 근거가 없는 말을 읽기 전에 걸러 낸다. 화면을 못 보는 사용자는 틀린 말을 확인하기 어렵다.
import type { HistoryItem, TagInfo } from './types';

const NO_PRICE = '가격 정보가 없어 예산 안인지는 확인할 수 없어요.';
const NO_TAG = '지금 확인 중인 택이 없어 이 옷의 소재는 알 수 없어요. 택을 다시 찍어 주세요.';

const claimsWithinBudget = (s: string) => /예산.{0,25}(이내|안에|안이|안으로|범위)/.test(s) && !/없|어려|알 수|아니|초과|넘|\?|인지/.test(s);
const claimsMaterial = (s: string) => /(겉감|안감|충전재)/.test(s) && !/없|알 수|찍어|\?/.test(s);

export function guardReply(lines: string[], tag: TagInfo | null, history: HistoryItem[]): string[] {
  const hasPrice = tag?.price?.amount_krw != null || history.some((h) => h.price_krw != null);
  const out = lines.map((s) => (!hasPrice && claimsWithinBudget(s) ? NO_PRICE : !tag && claimsMaterial(s) ? NO_TAG : s));
  return out.filter((s, i) => out.indexOf(s) === i);
}
