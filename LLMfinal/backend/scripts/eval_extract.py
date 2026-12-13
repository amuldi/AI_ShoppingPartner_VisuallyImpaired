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


# 같은 뜻의 다른 표기는 같은 것으로 센다 (택마다 "겉감/외부/본체", "모/울"처럼 다르게 적기 때문)
PART_SYN = {"외부": "겉감", "겉": "겉감", "본체": "겉감", "몸판": "겉감", "표면": "겉감", "BODY": "겉감", "SHELL": "겉감",
            "FILL": "충전재", "LINING": "안감", "옷깃안쪽": "옷깃안쪽"}
FIBER_SYN = {"모": "울", "폴리아미드": "나일론", "엘라스탄": "폴리우레탄", "스판": "폴리우레탄", "스판덱스": "폴리우레탄",
             "아크릴릭": "아크릴", "견": "실크", "레이욘": "레이온", "코튼": "면", "린넨": "마", "리넨": "마", "폴리": "폴리에스터"}


COUNTRY_SYN = {"KOREA": "한국", "대한민국": "한국", "SOUTHKOREA": "한국", "MADEINKOREA": "한국", "CHINA": "중국", "VIETNAM": "베트남",
               "MADEINVIETNAM": "베트남", "INDIA": "인도", "INDONESIA": "인도네시아"}


def _part(p: str) -> str:
    p = re.sub(r"\s+", "", re.sub(r"\d+$", "", p)).removesuffix("부분")  # 겉감1/겉감 · "옷깃 안쪽"/"옷깃안쪽" 은 같은 부위
    return PART_SYN.get(p, p)


def norm(field: str, v):
    if v in (None, "", []):
        return None
    if field == "composition":  # 부위 이름·섬유 별칭 차이는 무시하고 섬유·혼용률로 비교
        single = {p: sum(1 for q, _, _ in v if q == p) == 1 for p, _, _ in v}  # 섬유가 하나뿐인 부위는 %가 없어도 100%
        return sorted(
            (_part(p), FIBER_SYN.get(re.sub(r"\s+", "", f), re.sub(r"\s+", "", f)), float(pc) if pc is not None else (100.0 if single[p] else None))
            for p, f, pc in v
        )
    if field == "size_label" and isinstance(v, str):  # 단위(cm·호)·물결표·앞의 0은 같은 사이즈로 본다
        v = re.sub(r"\s+|cm|호", "", v, flags=re.I).replace("~", "-")
        return re.sub(r"^0+(?=\d)", "", v).upper()
    if field == "country_of_origin" and isinstance(v, str):
        k = re.sub(r"\s+", "", v).upper()
        return COUNTRY_SYN.get(k, k)
    if field == "product_code" and isinstance(v, str):  # 글꼴에서 O와 0은 구별하기 어렵다
        return re.sub(r"\s+", "", v).upper().replace("O", "0")
    if isinstance(v, str):
        return re.sub(r"\s+", "", v).upper()
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", default=f"extract_{TASK_MODELS['tag_extract']}.json")
    ap.add_argument("--subset", choices=["all", "original37", "new93"], default="all",
                    help="original37: 처음 사람이 대조한 37장, new93: 나중에 늘린 93장(labeled_by=assistant)")
    ap.add_argument("--by-model", action="store_true", help="실제로 응답한 모델 종류(Flash / Flash-Lite)별 정확도도 출력")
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
    if args.subset != "all":
        labels = {k: v for k, v in labels.items() if (args.subset == "new93") == ("labeled_by" in v)}
    hit = {f: 0 for f in FIELDS}
    n = 0
    lenient_brand = 0  # 한글로 옮겨 적은 표기·정식 이름·문장부호 차이를 허용한 보조 지표(brand_ko)
    grp: dict[str, list[int]] = {}  # 응답 모델 종류 → [택 수, 맞은 항목 수]
    for key, gold in labels.items():
        pred = extracted.get(key, {}).get("tag")
        if not pred:
            continue
        n += 1
        p = flatten(pred)
        g = grp.setdefault("Flash-Lite" if "lite" in str(extracted[key].get("meta", {}).get("model", "")) else "Flash", [0, 0])
        g[0] += 1
        for f in FIELDS:
            alts = [norm(f, a) for a in gold.get(f + "_alt", [])]  # 라벨에 같은 뜻의 표기가 둘 이상 있는 경우(예: 사이즈 '3' / '88-92-165')
            ok = norm(f, p[f]) == norm(f, gold.get(f)) or (p[f] is not None and norm(f, p[f]) in alts)
            hit[f] += ok
            g[1] += ok
            if f == "brand":
                lenient_brand += ok or (p[f] is not None and norm(f, p[f]) in [norm(f, a) for a in gold.get("brand_ko", [])])
            if not ok:
                print(f"  ✗ {key} {f}: 예측={p[f]!r} 정답={gold.get(f)!r}")
    print(f"\n채점한 택 {n}장")
    for f in FIELDS:
        print(f"  {f:18} {hit[f]}/{n} = {hit[f] / n:.0%}" if n else f"  {f}: -")
    if n:
        print(f"  {'전체(필드 평균)':16} {sum(hit.values()) / (n * len(FIELDS)):.0%}")
    if n:
        print(f"  (보조) 브랜드 표기 허용     {lenient_brand}/{n} = {lenient_brand / n:.0%}  ← 한글 표기(콜롬비아 등)를 정답으로 인정")
    if args.by_model:
        for name, (cnt, ok_) in sorted(grp.items()):
            print(f"  [{name}] 택 {cnt}장, 항목 일치 {ok_}/{cnt * len(FIELDS)} = {ok_ / (cnt * len(FIELDS)):.1%}")


if __name__ == "__main__":
    main()
