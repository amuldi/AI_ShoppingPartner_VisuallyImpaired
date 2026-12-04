"""시연 저장소 채우기: 일괄 판독 결과(data/results/extract_*.json)를 사진과 짝지어 넣는다.

품질 판정은 scripts.run_quality를 돌릴 때 자동으로 저장된다.
직접 찍은 시연용 사진은 data/tags/demo/ 에 넣고 run_extract → seed_cache 순서로 돌리면 된다.

사용법 (backend 폴더에서):
  .venv/bin/python -m scripts.seed_cache
"""
import argparse
import json

from app.config import DATA_DIR, TASK_MODELS
from app.services import cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", default=f"extract_{TASK_MODELS['tag_extract']}.json")
    args = ap.parse_args()
    results = json.loads((DATA_DIR / "results" / args.extract).read_text())
    n = 0
    for key, v in results.items():
        img = DATA_DIR / "tags" / key
        if "tag" in v and img.exists():
            cache.put_extract(img.read_bytes(), v["tag"], v["meta"])
            n += 1
    print(f"택 판독 {n}개 저장 → {cache.CACHE_DIR}")
    print(f"품질 판정 {len(cache._load('quality'))}개, 최저가 {len(cache._load('price'))}개 저장되어 있음")


if __name__ == "__main__":
    main()
