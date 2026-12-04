"""택 판독 정확도: 판독 결과 vs 사람이 확인한 정답(data/labels/tags.json), 항목별 일치율.

정답 파일 만들기:
  .venv/bin/python -m scripts.eval_extract --init
  → 판독 결과로 초안을 만든다(verified=false). 사진을 보며 고치고 verified를 true로 바꾼 것만 채점한다.
    초안을 고치지 않고 true로 바꾸면 모델이 스스로를 채점하는 셈이니 반드시 사진과 대조한다.
채점:
  .venv/bin/python -m scripts.eval_extract
"""
import argparse
import json
import re

from app.config import DATA_DIR, TASK_MODELS

FIELDS = ["brand", "product_code", "price_krw", "size_label", "composition", "country_of_origin"]
LABELS = DATA_DIR / "labels" / "tags.json"


def flatten(tag: dict) -> dict:
    return {
        "brand": tag.get("brand"),
        "product_code": tag.get("product_code"),
        "price_krw": (tag.get("price") or {}).get("amount_krw"),
        "size_label": (tag.get("size") or {}).get("label"),
        "composition": sorted(
            [p["part"], f["fiber"], f["percent"]] for p in tag.get("composition", []) for f in p["fibers"]
        ),
        "country_of_origin": tag.get("country_of_origin"),
    }


def norm(field: str, v):
    if v in (None, "", []):
        return None
    if field == "composition":  # 부위 이름 표기 차이(겉감1/겉감)는 무시하고 섬유·혼용률로 비교
        return sorted((re.sub(r"\d+$", "", p), f, float(pc) if pc is not None else None) for p, f, pc in v)
    if isinstance(v, str):
        return re.sub(r"\s+", "", v).upper()
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", default=f"extract_{TASK_MODELS['tag_extract']}.json")
    ap.add_argument("--init", action="store_true", help="판독 결과로 정답 초안 만들기 (기존 항목은 유지)")
    args = ap.parse_args()
    extracted = json.loads((DATA_DIR / "results" / args.extract).read_text())

    if args.init:
        LABELS.parent.mkdir(parents=True, exist_ok=True)
        labels = json.loads(LABELS.read_text()) if LABELS.exists() else {}
        for key, v in sorted(extracted.items()):
            if key not in labels and "tag" in v:
                labels[key] = {"verified": False, **flatten(v["tag"])}
        LABELS.write_text(json.dumps(labels, ensure_ascii=False, indent=1))
        print(f"초안 {len(labels)}개: {LABELS}  (사진과 대조해 고친 뒤 verified=true)")
        return

    labels = {k: v for k, v in json.loads(LABELS.read_text()).items() if v.get("verified")}
    hit = {f: 0 for f in FIELDS}
    n = 0
    for key, gold in labels.items():
        pred = extracted.get(key, {}).get("tag")
        if not pred:
            continue
        n += 1
        p = flatten(pred)
        for f in FIELDS:
            ok = norm(f, p[f]) == norm(f, gold.get(f))
            hit[f] += ok
            if not ok:
                print(f"  ✗ {key} {f}: 예측={p[f]!r} 정답={gold.get(f)!r}")
    print(f"\n채점한 택 {n}장")
    for f in FIELDS:
        print(f"  {f:18} {hit[f]}/{n} = {hit[f] / n:.0%}" if n else f"  {f}: -")
    if n:
        print(f"  {'전체(필드 평균)':16} {sum(hit.values()) / (n * len(FIELDS)):.0%}")


if __name__ == "__main__":
    main()
