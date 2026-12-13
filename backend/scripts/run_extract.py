"""data/tags 아래 이미지를 일괄 판독해 결과를 저장한다.

사용법 (backend 폴더에서):
  .venv/bin/python -m scripts.run_extract                      # 전체 (이미 성공한 것은 건너뜀, --redo로 다시)
  .venv/bin/python -m scripts.run_extract --only ko_08 ko_22   # 일부
  .venv/bin/python -m scripts.run_extract --model qwen3-vl:8b
"""
import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.config import ROOT_DIR, TASK_MODELS
from app.services.tag_extractor import extract_tag

DATA = ROOT_DIR / "data" / "tags"
OUT = ROOT_DIR / "data" / "results"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=TASK_MODELS["tag_extract"])
    ap.add_argument("--only", nargs="*", help="파일 이름(확장자 제외) 일부")
    ap.add_argument("--redo", action="store_true", help="이미 성공한 이미지도 다시 판독")
    ap.add_argument("--workers", type=int, default=1, help="동시에 판독할 사진 수 (API 모델용)")
    ap.add_argument("--interval", type=float, default=0.5, help="호출 간격(초). 무료 등급(분당 5회)은 13")
    args = ap.parse_args()

    files = sorted(p for p in DATA.glob("*/*.jpg"))
    if args.only:
        files = [p for p in files if p.stem in args.only]

    out_path = OUT / f"extract_{args.model}.json"
    OUT.mkdir(parents=True, exist_ok=True)
    results = json.loads(out_path.read_text()) if out_path.exists() else {}

    lock = threading.Lock()
    todo = [p for p in files if args.redo or "tag" not in results.get(f"{p.parent.name}/{p.name}", {})]

    def work(p: Path):
        key = f"{p.parent.name}/{p.name}"
        try:
            info, meta = extract_tag(p.read_bytes(), model=args.model)
            res = {"tag": info.model_dump(mode="json"), "meta": meta}
            msg = f"OK   {key}  {meta['latency_s']}s  {meta['model']}  readability={info.readability.value}"
        except Exception as e:
            res, msg = {"error": str(e)}, f"FAIL {key}  {str(e)[:150]}"
        with lock:
            results[key] = res
            print(msg, flush=True)
            out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1))
        time.sleep(args.interval)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, todo))
    print(f"\n저장: {out_path}")


if __name__ == "__main__":
    main()
