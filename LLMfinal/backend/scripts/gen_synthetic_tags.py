"""정답이 있는 합성 택 이미지를 만든다 (Pillow + numpy).

실제 택 사진 37장만으로는 표본이 작아서, 한국 택 양식을 코드로 그려 130장을 더 만든다.
정답(JSON)은 이미지를 그릴 때 쓴 값 그대로라서 사람이 다시 확인할 필요가 없고(자기 채점 문제 없음),
가상 브랜드만 써서 상표·저작권 문제도 없다.

양식 5종:  price(가격택)  comp(혼용률 라벨)  size(사이즈 라벨)  care(세탁 기호+혼용률)  combo(브랜드·사이즈·혼용률 봉제 라벨)
난이도 3단계: easy(정면·선명)  medium(약간 기울고 흐림)  hard(많이 기울고 어두움·번짐·노이즈)

사용:  python3 -m scripts.gen_synthetic_tags            (backend 폴더에서, 시스템 python3 — numpy 필요)
결과:  data/synthetic/tags/*.jpg,  data/synthetic/labels.json
"""
import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "synthetic"
IMG = OUT / "tags"

SD = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
SUP = "/System/Library/Fonts/Supplemental/"
KO_FONTS = [(SD, 0), (SD, 4), (SD, 6), (SUP + "AppleGothic.ttf", 0), (SUP + "Arial Unicode.ttf", 0), (SUP + "AppleMyungjo.ttf", 0)]
LAT_FONTS = [(SUP + "Arial.ttf", 0), (SUP + "Arial Bold.ttf", 0), (SUP + "Arial Narrow Bold.ttf", 0), (SUP + "DIN Condensed Bold.ttf", 0),
             (SUP + "Courier New Bold.ttf", 0), ("/System/Library/Fonts/Helvetica.ttc", 1), ("/System/Library/Fonts/HelveticaNeue.ttc", 1)]

BRANDS = ["MOREN", "LUNO", "NORDIC FIT", "SOLEIL", "ARCTIC LINE", "하루결", "모아니", "오르다", "달빛공방", "URBAN MILL", "KELA",
          "PINEWOOD", "사계절", "TOWNE", "BASIC LAB", "GRAYWELL", "온결", "ALPEN", "MIRO", "숲길", "VELLA", "마루", "HANDEL", "BLUE ORCA"]
PRODUCTS = ["오버핏 맨투맨", "경량 패딩 자켓", "슬랙스 팬츠", "니트 가디건", "후드 집업", "데님 팬츠", "와이드 코튼 팬츠", "옥스퍼드 셔츠",
            "울 블렌드 코트", "조거 팬츠", "기모 티셔츠", "플리스 자켓", "린넨 셔츠", "트렌치 코트", "카고 팬츠", "라운드 니트", "윈드 브레이커"]
COLORS = ["BLACK", "NAVY", "CHARCOAL", "BEIGE", "IVORY", "KHAKI", "GRAY", "블랙", "네이비", "아이보리", "베이지", "카키"]

# (한글 표준명, 영문 표기)
FIBERS = {"면": "COTTON", "폴리에스터": "POLYESTER", "폴리우레탄": "POLYURETHANE", "나일론": "NYLON", "울": "WOOL", "아크릴": "ACRYLIC",
          "레이온": "RAYON", "오리솜털": "DUCK DOWN", "오리깃털": "DUCK FEATHER", "거위솜털": "GOOSE DOWN", "거위깃털": "GOOSE FEATHER"}
COUNTRIES = {"한국": "KOREA", "베트남": "VIETNAM", "중국": "CHINA", "인도네시아": "INDONESIA", "방글라데시": "BANGLADESH", "캄보디아": "CAMBODIA"}
PART_EN = {"겉감": "OUTER SHELL", "안감": "LINING", "충전재": "FILLING", "본체": "BODY"}

# 혼용률 후보 (부위별 [섬유, %] 목록)
COMPOSITIONS = [
    {"본체": [("면", 100)]}, {"본체": [("폴리에스터", 100)]}, {"본체": [("울", 100)]}, {"본체": [("나일론", 100)]},
    {"본체": [("면", 95), ("폴리우레탄", 5)]}, {"본체": [("면", 60), ("폴리에스터", 40)]}, {"본체": [("울", 50), ("아크릴", 50)]},
    {"본체": [("폴리에스터", 65), ("레이온", 30), ("폴리우레탄", 5)]}, {"본체": [("아크릴", 70), ("나일론", 30)]},
    {"본체": [("레이온", 70), ("나일론", 30)]}, {"본체": [("면", 98), ("폴리우레탄", 2)]}, {"본체": [("울", 80), ("나일론", 20)]},
    {"겉감": [("나일론", 100)], "안감": [("폴리에스터", 100)]},
    {"겉감": [("폴리에스터", 100)], "안감": [("폴리에스터", 100)], "충전재": [("폴리에스터", 100)]},
    {"겉감": [("나일론", 100)], "안감": [("나일론", 100)], "충전재": [("오리솜털", 80), ("오리깃털", 20)]},
    {"겉감": [("폴리에스터", 100)], "안감": [("폴리에스터", 100)], "충전재": [("거위솜털", 90), ("거위깃털", 10)]},
    {"겉감": [("울", 70), ("폴리에스터", 30)], "안감": [("폴리에스터", 100)]},
    {"겉감": [("면", 100)], "안감": [("면", 100)]},
    {"겉감": [("폴리에스터", 96), ("폴리우레탄", 4)], "안감": [("폴리에스터", 100)]},
]
SIZES = ["S", "M", "L", "XL", "XXL", "FREE", "90", "95", "100", "105", "110", "28", "30", "32", "34", "100(L)", "95(M)", "105(XL)"]


def font(rng, kind, size):
    path, idx = rng.choice(KO_FONTS if kind == "ko" else LAT_FONTS)
    return ImageFont.truetype(path, size, index=idx)


def ko_font(size, bold=False, serif=False):
    if serif:
        return ImageFont.truetype(SUP + "AppleMyungjo.ttf", size)
    return ImageFont.truetype(SD, size, index=6 if bold else 0)


def won(n):
    return f"{n:,}"


def fabric(rng, w, h):
    """직물 질감 배경."""
    base = np.array([rng.randint(40, 215) for _ in range(3)], dtype=np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    period = rng.uniform(3, 9)
    weave = 10 * np.sin(xx / period * 2 * math.pi) * np.sin(yy / period * 2 * math.pi)
    noise = np.random.RandomState(rng.randint(0, 9999)).normal(0, 7, (h, w))
    tone = (weave + noise)[..., None]
    arr = np.clip(base[None, None, :] + tone, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def paper(rng, w, h, color):
    arr = np.full((h, w, 3), color, dtype=np.float32)
    arr += np.random.RandomState(rng.randint(0, 9999)).normal(0, 3, (h, w, 1))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def barcode(d, x, y, w, h, rng, fill=(20, 20, 20)):
    cx = x
    while cx < x + w:
        bw = rng.choice([2, 2, 3, 4])
        if rng.random() < 0.6:
            d.rectangle([cx, y, cx + bw - 1, y + h], fill=fill)
        cx += bw + rng.choice([1, 2, 2, 3])


def care_symbols(d, x, y, s, rng, fill=(20, 20, 20), n=5):
    """간단한 세탁 기호 5개(물세탁·표백·건조·다림질·드라이)."""
    for i in range(n):
        cx = x + i * (s + s // 3)
        if i == 0:  # 물세탁 통 + 온도
            d.polygon([(cx, y + s // 4), (cx + s, y + s // 4), (cx + int(s * .85), y + s), (cx + int(s * .15), y + s)], outline=fill, width=3)
            d.text((cx + s // 2, y + s * 0.6), str(rng.choice([30, 40])), fill=fill, font=ko_font(max(10, s // 3), True), anchor="mm")
        elif i == 1:  # 삼각형(표백) + X
            d.polygon([(cx + s // 2, y), (cx, y + s), (cx + s, y + s)], outline=fill, width=3)
            if rng.random() < .7:
                d.line([(cx, y), (cx + s, y + s)], fill=fill, width=3); d.line([(cx + s, y), (cx, y + s)], fill=fill, width=3)
        elif i == 2:  # 사각+원(건조)
            d.rectangle([cx, y, cx + s, y + s], outline=fill, width=3)
            d.ellipse([cx + s // 5, y + s // 5, cx + s * 4 // 5, y + s * 4 // 5], outline=fill, width=3)
        elif i == 3:  # 다리미
            d.polygon([(cx, y + s), (cx + s, y + s), (cx + s, y + s // 2), (cx + s // 2, y + s // 4), (cx, y + s // 4)], outline=fill, width=3)
            d.ellipse([cx + s // 3, y + s // 2, cx + s // 3 + 8, y + s // 2 + 8], fill=fill)
        else:  # 원(드라이)
            d.ellipse([cx, y, cx + s, y + s], outline=fill, width=3)
            d.text((cx + s // 2, y + s // 2), "P", fill=fill, font=ko_font(max(10, s // 2), True), anchor="mm")


def comp_lines(comp, lang, rng):
    """혼용률을 라벨에 적는 문자열 목록. lang: ko | en | both"""
    lines = []
    for part, fibers in comp.items():
        def fs(f, p):
            en = FIBERS[f]
            if lang == "ko": return f"{f} {p}%"
            if lang == "en": return f"{en} {p}%"
            return f"{f}({en}) {p}%"
        body = "  ".join(fs(f, p) for f, p in fibers)
        if part == "본체":
            lines.extend([fs(f, p) for f, p in fibers] if (lang != "ko" and len(fibers) > 1) else [body])
        else:
            head = part if lang == "ko" else (PART_EN[part] if lang == "en" else f"{part}[{PART_EN[part]}]")
            if lang == "ko" or len(fibers) == 1:
                lines.append(f"{head}  {body}")
            else:
                lines.append(head)
                lines.extend("   " + fs(f, p) for f, p in fibers)
    return lines


# ───────────────────────── 양식별 라벨 그리기 ─────────────────────────

def make_price(rng):
    W, H = 640, 960
    pal = rng.choice([((250, 250, 245), (25, 25, 25)), ((235, 225, 205), (40, 30, 20)), ((30, 30, 32), (240, 240, 240)),
                      ((220, 232, 240), (20, 40, 70)), ((245, 240, 230), (90, 20, 20))])
    im = paper(rng, W, H, pal[0]); d = ImageDraw.Draw(im); fg = pal[1]
    d.ellipse([W // 2 - 22, 34, W // 2 + 22, 78], fill=(120, 120, 120)); d.ellipse([W // 2 - 12, 44, W // 2 + 12, 68], fill=pal[0])
    brand = rng.choice(BRANDS); name = rng.choice(PRODUCTS)
    code = f"{rng.choice(['MM','LK','NF','SL','HG','CP','UT'])}{rng.randint(1,9)}{rng.choice(['A','B','C','F','K','W'])}{rng.randint(10,99)}{rng.choice(['TS','PT','JK','CT','KN','SH'])}{rng.randint(100,999)}"
    color = rng.choice(COLORS); size = rng.choice(SIZES)
    price = rng.choice([19900, 24900, 29900, 34900, 39900, 49000, 59000, 69900, 79000, 89000, 99000, 119000, 129000, 149000, 189000, 229000, 259000, 299000])
    sale = rng.random() < 0.3
    original = int(round(price * rng.choice([1.25, 1.4, 1.6, 2.0]), -2)) if sale else None
    bf = font(rng, "lat", 66) if brand.isascii() else ko_font(64, True)
    d.text((W // 2, 150), brand, fill=fg, font=bf, anchor="mm")
    d.line([(60, 205), (W - 60, 205)], fill=fg, width=2)
    d.text((W // 2, 262), name, fill=fg, font=ko_font(36), anchor="mm")
    sf = font(rng, "lat", 30)
    d.text((70, 340), "STYLE NO.", fill=fg, font=sf); d.text((W - 70, 340), code, fill=fg, font=sf, anchor="ra")
    d.text((70, 396), "COLOR", fill=fg, font=sf); d.text((W - 70, 396), color, fill=fg, font=ko_font(30) if not color.isascii() else sf, anchor="ra")
    d.text((70, 452), "SIZE", fill=fg, font=sf); d.text((W - 70, 452), size, fill=fg, font=sf, anchor="ra")
    py = 590
    if sale:
        d.text((W // 2, py - 20), f"₩{won(original)}", fill=(130, 130, 130), font=font(rng, "lat", 34), anchor="mm")
        d.line([(W // 2 - 110, py - 20), (W // 2 + 110, py - 20)], fill=(130, 130, 130), width=3)
        d.ellipse([W // 2 - 150, py + 10, W // 2 + 150, py + 140], fill=(220, 60, 40))
        txt = f"{won(price)}원"; d.text((W // 2, py + 75), txt, fill=(255, 255, 255), font=ko_font(52, True), anchor="mm")
    else:
        style = rng.choice(["₩{}", "{}원", "KRW {}", "₩{}"])
        d.text((W // 2, py + 40), style.format(won(price)), fill=fg, font=ko_font(60, True) if "원" in style else font(rng, "lat", 62), anchor="mm")
    barcode(d, 100, 760, W - 200, 90, rng, fg)
    d.text((W // 2, 880), f"{rng.randint(10**11, 10**12 - 1)}", fill=fg, font=font(rng, "lat", 26), anchor="mm")
    gold = {"brand": brand, "product_code": code, "price_krw": price, "size_label": size, "composition": [], "country_of_origin": None}
    return im, gold


def make_comp(rng):
    W, H = 760, 1000
    pal = rng.choice([((252, 252, 250), (20, 20, 20)), ((238, 236, 228), (30, 30, 30)), ((200, 200, 205), (15, 15, 15))])
    im = paper(rng, W, H, pal[0]); d = ImageDraw.Draw(im); fg = pal[1]
    lang = rng.choice(["ko", "ko", "both", "en"]); comp = rng.choice(COMPOSITIONS)
    country = rng.choice(list(COUNTRIES)); name = rng.choice(PRODUCTS)
    y = 50
    d.text((W // 2, y), "품질 표시" if lang != "en" else "COMPOSITION", fill=fg, font=ko_font(38, True), anchor="mm"); y += 70
    cf = ko_font(32) if lang != "en" else font(rng, "lat", 32)
    d.text((50, y), "품명  " + name if lang != "en" else "ITEM  GARMENT", fill=fg, font=ko_font(32) if lang != "en" else cf); y += 56
    label = "혼용률" if lang == "ko" else ("혼용률 / CONTENTS" if lang == "both" else "CONTENTS")
    d.text((50, y), label, fill=fg, font=ko_font(30, True)); y += 52
    for ln in comp_lines(comp, lang, rng):
        d.text((70, y), ln, fill=fg, font=ko_font(30) if lang != "en" else font(rng, "lat", 30)); y += 48
    y += 14
    c_txt = {"ko": f"제조국  {country}", "both": f"제조국 {country} / MADE IN {COUNTRIES[country]}", "en": f"MADE IN {COUNTRIES[country]}"}[lang]
    d.text((50, y), c_txt, fill=fg, font=ko_font(30) if lang != "en" else font(rng, "lat", 30)); y += 56
    if rng.random() < .6:
        d.text((50, y), f"제조연월  202{rng.randint(2,5)}.{rng.randint(1,12):02d}", fill=fg, font=ko_font(26)); y += 46
    d.text((50, y), "취급 시 주의사항은 케어라벨 참조" if lang != "en" else "SEE CARE LABEL", fill=fg, font=ko_font(24))
    y += 30
    flat = [(part, f, p) for part, fibers in comp.items() for f, p in fibers]
    gold = {"brand": None, "product_code": None, "price_krw": None, "size_label": None,
            "composition": [[p_, f, float(pc)] for p_, f, pc in flat], "country_of_origin": country}
    im = im.crop((0, 0, W, min(H, y + 110)))
    return im, gold


def make_size(rng):
    W, H = 640, rng.choice([380, 460, 520])
    pal = rng.choice([((250, 250, 250), (20, 20, 20)), ((24, 24, 28), (235, 235, 235)), ((225, 215, 190), (50, 35, 20))])
    im = paper(rng, W, H, pal[0]); d = ImageDraw.Draw(im); fg = pal[1]
    size = rng.choice(SIZES); brand = rng.choice(BRANDS) if rng.random() < .5 else None
    if brand:
        d.text((W // 2, 62), brand, fill=fg, font=font(rng, "lat", 44) if brand.isascii() else ko_font(42, True), anchor="mm")
    d.text((W // 2, H // 2 + (10 if brand else 0)), size, fill=fg, font=font(rng, "lat", 150 if len(size) < 5 else 110), anchor="mm")
    if rng.random() < .55:
        ch = rng.choice([86, 90, 94, 98, 100, 104, 108]); wa = rng.choice([72, 76, 80, 84, 88, 92])
        d.text((W // 2, H - 40), f"신체치수 가슴 {ch}  허리 {wa} (cm)", fill=fg, font=ko_font(24), anchor="mm")
    gold = {"brand": brand, "product_code": None, "price_krw": None, "size_label": size, "composition": [], "country_of_origin": None}
    return im, gold


def make_care(rng):
    W, H = 760, 1000
    pal = rng.choice([((250, 250, 248), (20, 20, 20)), ((236, 232, 222), (30, 30, 30))])
    im = paper(rng, W, H, pal[0]); d = ImageDraw.Draw(im); fg = pal[1]
    comp = rng.choice(COMPOSITIONS); country = rng.choice(list(COUNTRIES)); lang = rng.choice(["ko", "both"])
    care_symbols(d, 50, 40, 90, rng, fg)
    y = 190
    for ln in ["물세탁 30℃ 이하 / 표백제 사용 금지", "건조기 사용 금지 / 중온 다림질", "단독 세탁 · 물빠짐 주의"][: rng.choice([2, 3])]:
        d.text((50, y), ln, fill=fg, font=ko_font(28)); y += 46
    y += 20
    d.text((50, y), "혼용률" if lang == "ko" else "혼용률 / FIBER CONTENT", fill=fg, font=ko_font(30, True)); y += 50
    for ln in comp_lines(comp, lang, rng):
        d.text((70, y), ln, fill=fg, font=ko_font(28)); y += 44
    d.text((50, y + 14), f"제조국 {country}", fill=fg, font=ko_font(28)); y += 60
    flat = [(part, f, p) for part, fibers in comp.items() for f, p in fibers]
    gold = {"brand": None, "product_code": None, "price_krw": None, "size_label": None,
            "composition": [[p_, f, float(pc)] for p_, f, pc in flat], "country_of_origin": country}
    return im, gold


def make_combo(rng):
    W, H = 820, 560
    pal = rng.choice([((28, 36, 58), (240, 240, 240)), ((34, 34, 34), (235, 235, 235)), ((245, 245, 242), (20, 20, 20))])
    im = paper(rng, W, H, pal[0]); d = ImageDraw.Draw(im); fg = pal[1]
    for x in range(12, W - 10, 16):
        d.line([(x, 8), (x + 8, 8)], fill=fg, width=1); d.line([(x, H - 9), (x + 8, H - 9)], fill=fg, width=1)
    brand = rng.choice(BRANDS); size = rng.choice(SIZES); comp = rng.choice(COMPOSITIONS[:12]); country = rng.choice(list(COUNTRIES))
    code = f"{rng.choice(['MM','LK','NF','SL'])}{rng.randint(100, 999)}-{rng.randint(10, 99)}"
    d.text((40, 60), brand, fill=fg, font=font(rng, "lat", 50) if brand.isascii() else ko_font(48, True), anchor="lm")
    d.text((W - 40, 60), size, fill=fg, font=font(rng, "lat", 64), anchor="rm")
    d.line([(40, 110), (W - 40, 110)], fill=fg, width=2)
    y = 140
    for ln in comp_lines(comp, "both", rng):
        d.text((40, y), ln, fill=fg, font=ko_font(28)); y += 44
    d.text((40, y + 10), f"{COUNTRIES[country]} · MADE IN {COUNTRIES[country]}  (제조국 {country})", fill=fg, font=ko_font(24))
    d.text((40, H - 70), f"STYLE {code}", fill=fg, font=font(rng, "lat", 28))
    care_symbols(d, W - 40 - 5 * 56, H - 90, 40, rng, fg)
    flat = [(part, f, p) for part, fibers in comp.items() for f, p in fibers]
    gold = {"brand": brand, "product_code": code, "price_krw": None, "size_label": size,
            "composition": [[p_, f, float(pc)] for p_, f, pc in flat], "country_of_origin": country}
    return im, gold


MAKERS = {"price": make_price, "comp": make_comp, "size": make_size, "care": make_care, "combo": make_combo}
COUNT = {"price": 36, "comp": 30, "size": 20, "care": 26, "combo": 18}  # 합 130


# ───────────────────────── 촬영 환경 흉내 (배경·기울기·흐림·노이즈) ─────────────────────────

def shoot(label: Image.Image, rng, level: str):
    W, H = 1280, 960
    bg = fabric(rng, W, H)
    frac = {"easy": rng.uniform(0.62, 0.85), "medium": rng.uniform(0.55, 0.78), "hard": rng.uniform(0.48, 0.68)}[level]
    scale = frac * min(W / label.width, H / label.height)
    lab = label.resize((int(label.width * scale), int(label.height * scale)), Image.LANCZOS).convert("RGBA")
    ang = {"easy": rng.uniform(-3, 3), "medium": rng.uniform(-10, 10), "hard": rng.choice([-1, 1]) * rng.uniform(10, 22)}[level]
    shadow = Image.new("RGBA", lab.size, (0, 0, 0, 140)).filter(ImageFilter.GaussianBlur(8))
    sh_big = Image.new("RGBA", (lab.width + 60, lab.height + 60), (0, 0, 0, 0)); sh_big.paste(shadow, (30, 38))
    lab = lab.rotate(ang, expand=True, resample=Image.BICUBIC)
    sh_big = sh_big.rotate(ang, expand=True, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
    x = (W - lab.width) // 2 + rng.randint(-60, 60); y = (H - lab.height) // 2 + rng.randint(-40, 40)
    canvas = bg.convert("RGBA")
    canvas.alpha_composite(sh_big, (x - 30, y - 30)); canvas.alpha_composite(lab, (x, y))
    im = canvas.convert("RGB")
    if level != "easy":  # 원근(비스듬히 촬영)
        k = 0.05 if level == "medium" else 0.11
        dx, dy = rng.uniform(-k, k) * W, rng.uniform(-k, k) * H
        im = im.transform(im.size, Image.QUAD, (dx, dy, -dx / 2, H - dy, W + dx / 2, H + dy, W - dx, -dy), resample=Image.BICUBIC)
        m = int(0.07 * W)
        im = im.crop((m, m, W - m, H - m)).resize((W, H), Image.LANCZOS)
    arr = np.asarray(im).astype(np.float32)
    # 조명 기울기
    gx = np.linspace(rng.uniform(.75, 1.0) if level != "easy" else 1.0, rng.uniform(1.0, 1.15), W)[None, :, None]
    arr = arr * gx
    if level == "hard":
        arr = arr * rng.uniform(0.6, 0.85)  # 어두운 매장
    sigma = {"easy": 0, "medium": rng.uniform(0.5, 1.0), "hard": rng.uniform(1.3, 2.2)}[level]
    noise = {"easy": 2, "medium": 5, "hard": 11}[level]
    arr = arr + np.random.RandomState(rng.randint(0, 9999)).normal(0, noise, arr.shape)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    if sigma:
        im = im.filter(ImageFilter.GaussianBlur(sigma))
    return im, {"easy": 92, "medium": 82, "hard": 68}[level]


def main():
    rng = random.Random(20261209)
    IMG.mkdir(parents=True, exist_ok=True)
    kinds = [k for k, n in COUNT.items() for _ in range(n)]
    rng.shuffle(kinds)
    levels = (["easy"] * 44 + ["medium"] * 44 + ["hard"] * 42)
    rng.shuffle(levels)
    counters = {k: 0 for k in COUNT}
    labels = {}
    for kind, level in zip(kinds, levels):
        counters[kind] += 1
        label, gold = MAKERS[kind](rng)
        im, q = shoot(label, rng, level)
        name = f"{kind}_{counters[kind]:02d}.jpg"
        im.save(IMG / name, quality=q)
        labels[f"synthetic/{name}"] = {"verified": True, "kind": kind, "level": level, **gold}
    (OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=1))
    from collections import Counter
    print(f"{len(labels)}장 생성 → {IMG}")
    print("양식:", dict(Counter(v["kind"] for v in labels.values())), " 난이도:", dict(Counter(v["level"] for v in labels.values())))


if __name__ == "__main__":
    main()
