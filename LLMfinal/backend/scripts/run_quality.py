"""품질 판정 평가: 같은 입력을 N번 반복한 일관성 + (정답이 있으면) 정답 등급 일치율.

입력: data/results/extract_<판독 모델>.json 중 소재가 읽힌 택
정답: data/labels/quality.json  {"web_ko/ko_18.jpg": {"durability": "fair", "care": "unknown", ...}, ...}
      (사람이 기준표를 보고 직접 적는다. 없으면 일관성만 잰다)

사용법 (backend 폴더에서):
  .venv/bin/python -m scripts.run_quality --repeat 3
  .venv/bin/python -m scripts.run_quality --only ko_18 ko_23 --model gemini-3.6-flash
"""
import argparse
import json
import time
from collections import Counter

from app.config import DATA_DIR, TASK_MODELS
from app.schemas import TagInfo
from app.services import cache
from app.services.quality import judge_quality

CRITERIA = ["durability", "care", "comfort", "fitness"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", default=f"extract_{TASK_MODELS['tag_extract']}.json")
    ap.add_argument("--model", default=TASK_MODELS["quality_judge"])
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--only", nargs="*", help="파일 이름(확장자 제외)")
    ap.add_argument("--skip", nargs="*", default=[], help="제외할 파일 이름(확장자 제외)")
    ap.add_argument("--limit", type=int, default=None, help="최대 옷 수 (무료 한도 절약)")
    ap.add_argument("--interval", type=float, default=0.5, help="호출 간격(초). 무료 등급(분당 5회)은 13")
    args = ap.parse_args()

    extracted = json.loads((DATA_DIR / "results" / args.extract).read_text())
    labels_path = DATA_DIR / "labels" / "quality.json"
    labels = json.loads(labels_path.read_text()) if labels_path.exists() else {}

    out_path = DATA_DIR / "results" / f"quality_{args.model}_r{args.repeat}.json"
    # 이전 결과에 합친다 (한도 때문에 나눠 돌려도 결과가 쌓이도록)
    results: dict = json.loads(out_path.read_text())["results"] if out_path.exists() else {}
    done_now = 0
    latencies = []

    for key, v in extracted.items():
        if "tag" not in v or not v["tag"]["composition"]:
            continue
        if args.only and key.split("/")[-1].rsplit(".", 1)[0] not in args.only:
            continue
        if key.split("/")[-1].rsplit(".", 1)[0] in args.skip:
            continue
        tag = TagInfo.model_validate(v["tag"])
        if args.limit is not None and done_now >= args.limit:
            break
        runs = []
        try:
            for _ in range(args.repeat):
                q = judge_quality(tag, model=args.model)
                runs.append({g["criterion"]: g["grade"] for g in q["grades"]})
                latencies.append(q["meta"]["latency_s"])
                used_model = q["meta"]["model"]
                time.sleep(args.interval)
        except Exception as e:  # 한도 초과 등 → 이 옷은 건너뛰고 기록
            print(f"FAIL {key}  {str(e)[:120]}")
            if len(runs) < args.repeat:
                continue
        cache.put_quality(cache.quality_key(v["tag"], None), q)  # 시연용 저장 (앱 요청과 같은 키)
        row = {"garment_type": q["garment_type"], "model": used_model, "runs": runs, "consistent": {}, "correct": {}}
        for c in CRITERIA:
            grades = [r[c] for r in runs]
            row["consistent"][c] = len(set(grades)) == 1
            gold = labels.get(key, {}).get(c)
            if gold:
                row["correct"][c] = Counter(grades).most_common(1)[0][0] == gold
        results[key] = row
        done_now += 1
        print(f"{key:28} {q['garment_type']:4} " + "  ".join(f"{c[:4]}={'/'.join(r[c][0] for r in runs)}" for c in CRITERIA))

    cons = [v for r in results.values() for v in r["consistent"].values()]
    corr = [v for r in results.values() for v in r["correct"].values()]
    stable, total, correct, labeled = sum(cons), len(cons), sum(corr), len(corr)
    summary = {
        "model": args.model,
        "repeat": args.repeat,
        "items": len(results),
        "models_used": sorted({r["model"] for r in results.values()}),
        "consistency": round(stable / total, 3) if total else None,
        "accuracy": round(correct / labeled, 3) if labeled else None,
        "labeled_criteria": labeled,
        "mean_latency_s": round(sum(latencies) / len(latencies), 2) if latencies else None,
    }
    out_path.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1))
    print("\n", json.dumps(summary, ensure_ascii=False))
    print(f"저장: {out_path}")


if __name__ == "__main__":
    main()
