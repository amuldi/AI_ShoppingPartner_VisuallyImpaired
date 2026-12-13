// 같은 옷의 가격택과 소재/세탁 라벨을 따로 찍었을 때 하나의 TagInfo로 합친다.
import type { CompositionPart, TagInfo } from './types';

type CareItem = TagInfo['care'][number];

function mergeComposition(prev: CompositionPart[], next: CompositionPart[]): CompositionPart[] {
  if (!next.length) return prev;
  if (!prev.length) return next;
  const byPart = new Map<string, CompositionPart>();
  for (const p of prev) byPart.set(p.part, p);
  for (const p of next) byPart.set(p.part, p);
  return [...byPart.values()];
}

function mergeCare(prev: CareItem[], next: CareItem[]): CareItem[] {
  const seen = new Set<string>();
  const out: CareItem[] = [];
  for (const c of [...prev, ...next]) {
    const k = `${c.category}|${c.instruction}`;
    if (!seen.has(k)) {
      seen.add(k);
      out.push(c);
    }
  }
  return out;
}

export function mergeTags(prev: TagInfo, next: TagInfo): TagInfo {
  const prevBody = prev.size?.body;
  const nextBody = next.size?.body;
  const body = prevBody || nextBody
    ? {
        chest_cm: nextBody?.chest_cm ?? prevBody?.chest_cm ?? null,
        waist_cm: nextBody?.waist_cm ?? prevBody?.waist_cm ?? null,
        hip_cm: nextBody?.hip_cm ?? prevBody?.hip_cm ?? null,
        height_cm: nextBody?.height_cm ?? prevBody?.height_cm ?? null,
      }
    : null;
  const sizeLabel = next.size?.label ?? prev.size?.label ?? null;

  const amount = next.price?.amount_krw ?? prev.price?.amount_krw ?? null;
  const original = next.price?.original_krw ?? prev.price?.original_krw ?? null;
  const rawText = next.price?.raw_text ?? prev.price?.raw_text ?? null;

  return {
    label_types: [...new Set([...prev.label_types, ...next.label_types])],
    readability: prev.readability === 'good' || next.readability === 'good' ? 'good' : 'partial',
    brand: next.brand ?? prev.brand,
    product_name: next.product_name ?? prev.product_name,
    product_code: next.product_code ?? prev.product_code,
    color: next.color ?? prev.color,
    size: sizeLabel || body ? { label: sizeLabel, body } : null,
    price: amount != null || original != null || rawText ? { amount_krw: amount, original_krw: original, raw_text: rawText } : null,
    composition: mergeComposition(prev.composition, next.composition),
    care: mergeCare(prev.care, next.care),
    warnings: [...new Set([...prev.warnings, ...next.warnings])],
    country_of_origin: next.country_of_origin ?? prev.country_of_origin,
    manufacture_date: next.manufacture_date ?? prev.manufacture_date,
    uncertain_fields: [...new Set([...prev.uncertain_fields, ...next.uncertain_fields])],
  };
}

/** 한쪽 택만 찍혀서 다른 택을 이어 찍으면 좋은지 알려 준다 */
export function missingTagPart(tag: TagInfo | null | undefined): 'material' | 'price' | null {
  if (!tag || tag.readability === 'poor') return null;
  if (!tag.composition.length) return 'material';
  if (!tag.price?.amount_krw) return 'price';
  return null;
}
