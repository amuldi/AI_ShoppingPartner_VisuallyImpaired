"""합성 택 130장 판독 + 채점 (정답은 이미지를 그릴 때 쓴 값).

사용 (backend 폴더에서, .env에 GEMINI_API_KEY가 있는 상태):
  .venv/bin/python -m scripts.eval_synthetic                 # 판독(이어서 하기) + 채점
  .venv/bin/python -m scripts.eval_synthetic --score-only    # 저장된 판독 결과만 다시 채점
  .venv/bin/python -m scripts.eval_synthetic --limit 10      # 앞 10장만 시험
결과: data/results/synthetic_<모델>.json (판독 원본), data/results/synthetic_summary_<모델>.json (채점 요약)
"""
import argparse
import json
import statistics
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from app.config import ROOT_DIR, TASK_MODELS
from app.services.tag_extractor import extract_tag
from scripts.eval_extract import FIELDS, flatten, norm

SYN = ROOT_DIR / "data" / "synthetic"
OUT = ROOT_DIR / "data" / "results"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=TASK_MODELS["tag_extract"])
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=1, help="동시에 판독할 사진 수")
    args = ap.parse_args()

    labels = json.loads((SYN / "labels.json").read_text())
    keys = sorted(labels)[: args.limit or None]
    out_path = OUT / f"synthetic_{args.model}.json"
    results = json.loads(out_path.read_text()) if out_path.exists() else {}

    if not args.score_only:
        lock = threading.Lock()
        todo = [(i, key) for i, key in enumerate(keys, 1) if "tag" not in results.get(key, {})]

        def work(item):
            i, key = item
            img = SYN / "tags" / key.split("/")[1]
            try:
                info, meta = extract_tag(img.read_bytes(), model=args.model)  # Gemini는 과부하 시 다음 모델로 넘어감
                res, msg = {"tag": info.model_dump(mode="json"), "meta": meta}, f"[{i}/{len(keys)}] OK   {key}  {meta['latency_s']}s  {meta['model']}"
            except Exception as e:  # 한 장이 실패해도 계속한다
                res, msg = {"error": str(e)[:300]}, f"[{i}/{len(keys)}] FAIL {key}  {str(e)[:120]}"
            with lock:
                results[key] = res
                print(msg, flush=True)
                out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1))

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            list(ex.map(work, todo))

    # ── 채점 ──
    n = 0
    fail = 0
    hit = {f: 0 for f in FIELDS}
    asked = {f: 0 for f in FIELDS}  # 정답이 있는(null이 아닌) 항목 수 — 정답이 없는데 지어내면 오답으로 센다
    by_kind = defaultdict(lambda: [0, 0])   # [맞은 항목, 전체 항목]
    by_level = defaultdict(lambda: [0, 0])
    perfect = 0
    lat = []
    misses = []
    for key in keys:
        r = results.get(key, {})
        if "tag" not in r:
            fail += 1
            continue
        n += 1
        gold = labels[key]
        p = flatten(r["tag"])
        lat.append(r["meta"]["latency_s"])
        all_ok = True
        for f in FIELDS:
            ok = norm(f, p[f]) == norm(f, gold.get(f))
            hit[f] += ok
            asked[f] += 1
            by_kind[gold["kind"]][0] += ok; by_kind[gold["kind"]][1] += 1
            by_level[gold["level"]][0] += ok; by_level[gold["level"]][1] += 1
            if not ok:
                all_ok = False
                misses.append((key, f, p[f], gold.get(f)))
        perfect += all_ok
    total_hit = sum(hit.values())
    total = n * len(FIELDS)
    summary = {
        "model": args.model, "images": len(keys), "scored": n, "failed": fail,
        "field_accuracy": {f: round(hit[f] / n, 3) if n else None for f in FIELDS},
        "overall": round(total_hit / total, 3) if total else None,
        "all_fields_correct": f"{perfect}/{n}",
        "by_kind": {k: round(v[0] / v[1], 3) for k, v in sorted(by_kind.items())},
        "by_level": {k: round(v[0] / v[1], 3) for k, v in sorted(by_level.items())},
        "latency_mean_s": round(statistics.mean(lat), 1) if lat else None,
        "latency_median_s": round(statistics.median(lat), 1) if lat else None,
    }
    (OUT / f"synthetic_summary_{args.model}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print("\n=== 합성 택 채점 ===")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"\n틀린 항목 {len(misses)}개 (앞 40개)")
    for key, f, pred, gold in misses[:40]:
        print(f"  ✗ {key} {f}: 예측={pred!r} 정답={gold!r}")


if __name__ == "__main__":
    main()
