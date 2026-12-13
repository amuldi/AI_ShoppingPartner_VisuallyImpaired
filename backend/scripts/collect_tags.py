"""실제 택 사진 후보를 더 모은다 (Wikimedia Commons 공개 라이선스 + 웹 이미지 검색).

사용법 (backend 폴더에서):
  .venv/bin/python -m scripts.collect_tags --out /경로/후보폴더
후보만 내려받는다. 어떤 사진을 쓸지 고르고 정답 라벨을 붙이는 일은 사람이 사진을 보고 직접 한다.
출처 URL·검색어는 후보폴더의 candidates.json에 남긴다.
"""
import argparse
import concurrent.futures as cf
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from app.config import SERPAPI_KEY

UA = {"User-Agent": "course-project-data-collection/1.0"}
QUERIES = ["옷 소재 혼용률 택 사진", "의류 품질표시 라벨 섬유의 조성 사진", "옷 가격택 행택 판매가 사진", "패딩 충전재 거위털 오리털 라벨 사진",
           "니트 케어라벨 혼용률 사진", "청바지 내부 라벨 면 100% 사진", "의류 택 제조국 베트남 혼용률 폴리에스터 사진", "브랜드 옷 행택 품번 사이즈 가격 사진"]


def get(url: str, timeout: int = 40) -> bytes:
    for k in range(5):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(15 * (k + 1))
    raise RuntimeError("429")


def serp_images(q: str, page: int) -> list[dict]:
    p = {"engine": "google_images", "q": q, "gl": "kr", "hl": "ko", "ijn": page, "api_key": SERPAPI_KEY}
    d = json.loads(get("https://serpapi.com/search.json?" + urllib.parse.urlencode(p)))
    return [{"image_url": r.get("original"), "thumb": r.get("thumbnail"), "source_page": r.get("link"), "title": r.get("title"), "query": q}
            for r in d.get("images_results", []) if r.get("original")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", type=int, default=2)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cands, seen = [], set()
    for q in QUERIES:
        for pg in range(a.pages):
            try:
                for r in serp_images(q, pg):
                    if r["image_url"] not in seen:
                        seen.add(r["image_url"])
                        cands.append(r)
            except Exception as e:
                print("검색 실패", q, pg, str(e)[:80])
    print("후보", len(cands))

    def dl(i_r):
        i, r = i_r
        try:
            b = get(r["image_url"], 25)
            if len(b) < 15_000:
                return None
            f = out / f"c_{i:03d}.jpg"
            f.write_bytes(b)
            r["file"] = f.name
            return r
        except Exception:
            return None

    with cf.ThreadPoolExecutor(8) as ex:
        ok = [r for r in ex.map(dl, enumerate(cands)) if r]
    (out / "candidates.json").write_text(json.dumps(ok, ensure_ascii=False, indent=1))
    print("내려받음", len(ok))


if __name__ == "__main__":
    main()
