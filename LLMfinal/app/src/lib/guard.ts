// AI 답변 중 근거가 없는 말을 읽기 전에 걸러 낸다. 화면을 못 보는 사용자는 틀린 말을 확인하기 어렵다.
// 단, 실시간 트렌드/매장/상품 성분 검색 도구를 쓴 추천 답변은 그대로 통과시킨다.
import type { HistoryItem, TagInfo, ToolTrace } from './types';

const NO_PRICE = '가격 정보가 없어 예산 안인지는 확인할 수 없어요.';
const NO_TAG = '지금 확인 중인 택이 없어 이 옷의 소재는 알 수 없어요. 택을 다시 찍어 주세요.';

const claimsWithinBudget = (s: string) =>
  /예산.{0,25}(이내|안에|안이|안으로|범위)/.test(s) && !/없|어려|알 수|아니|초과|넘|\?|인지|설정/.test(s);

const claimsThisGarmentMaterial = (s: string) =>
  /(이 택|방금 찍은).{0,20}(겉감|안감|충전재|소재|혼용률)/.test(s) && !/없|알 수|찍어|\?/.test(s);

export function guardReply(
  lines: string[],
  tag: TagInfo | null,
  history: HistoryItem[],
  toolsUsed: ToolTrace[] = [],
): string[] {
  const usedSearch = toolsUsed.some(
    (t) =>
      t.tool === 'search_fashion_trends' ||
      t.tool === 'search_product_materials' ||
      t.tool === 'lookup_online_price',
  );
  if (usedSearch) return lines;
  const hasPrice = tag?.price?.amount_krw != null || history.some((h) => h.price_krw != null);
  const out = lines.map((s) =>
    !hasPrice && claimsWithinBudget(s) ? NO_PRICE : !tag && claimsThisGarmentMaterial(s) ? NO_TAG : s,
  );
  return out.filter((s, i) => out.indexOf(s) === i);
}
