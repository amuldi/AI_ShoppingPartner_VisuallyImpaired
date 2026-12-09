"""VLM 기반 택 정보 추출 (이미지 → TagInfo JSON)."""
import io
import re

from typing import Literal

from google.genai import types
from pydantic import BaseModel, Field
from PIL import Image, ImageOps

from app.schemas import CompositionPart, TagInfo
from app.services.llm_router import generate_structured

SYSTEM_PROMPT = """너는 의류 택·라벨을 판독하는 도구다. 결과는 저시력 사용자가 구매 결정을 할 때 쓰인다.
틀린 정보는 정보가 없는 것보다 해롭다.

규칙:
1. 사진에 실제로 보이는 글자와 기호만 적는다. 브랜드 지식이나 상식으로 추측해 채우지 않는다.
2. 보이지 않거나 읽을 수 없는 필드는 null(목록은 빈 목록)로 둔다.
3. 일부만 보이거나 확신이 낮은 값은 적되, 필드 이름을 uncertain_fields에 넣는다.
4. 숫자는 정규화한다: '₩476,000' → 476000, '84%' → 84, '100cm' → 100.
5. 섬유 이름은 한국어 표준명으로 바꾼다 (COTTON→면, POLYESTER→폴리에스터, NYLON→나일론,
   POLYURETHANE/SPANDEX/ELASTANE→폴리우레탄, WOOL→울, DUCK DOWN→오리솜털, DUCK FEATHER→오리깃털,
   GOOSE DOWN→거위솜털). 한·영 병기면 한 번만 적는다.
6. 세탁 기호는 기호 자체를 해석해 쉬운 한국어로 쓴다. 해석이 불확실하면 쓰지 않는다.
7. '신체치수'는 입는 사람의 몸 치수다. 옷의 실측 치수와 혼동하지 않는다.
8. 여러 언어로 같은 내용이 반복되면 한국어(없으면 영어) 기준으로 한 번만 적는다.
9. 색상명(예: 워시드 블랙, BEIGE, BLK/BLACK)은 color에만 넣고 product_name에 중복으로 넣지 않는다.
10. 제조국(country_of_origin)은 한국어 표준명으로 적는다 (VIETNAM→베트남, CHINA→중국, KOREA→한국, INDONESIA→인도네시아).
11. 가격택(행택)에 할인가 스티커(주황·빨강 스티커 등)가 붙어 있으면 스티커 가격을 amount_krw(현재 판매가)로, 그 아래 원래 정가를 original_krw로 적는다.
12. 택에 브랜드명이 크게 없어도 공식 웹사이트 주소(예: thenorthfacekorea.co.kr→노스페이스)나 택 뒤 옷의 로고(예: THE NORTH FACE→노스페이스), 한글 브랜드명(예: 8세컨즈→에잇세컨즈)이 보이면 brand에 적는다.
13. 한 사진에 가격택이 2장 이상 겹쳐 보이면 맨 앞(왼쪽 또는 위)에 놓인 택 1장을 본문 필드(size, price, product_code)로 읽는다.
    사이즈·품번·할인가·정가는 반드시 같은 택 안에서만 가져온다. 정가가 다른 택에 가려져 일부만 보이면 original_krw는 null이다. 사이즈는 왼쪽 택, 가격은 오른쪽 택처럼 섞지 않는다.
    나머지 택은 other_price_tags에 택마다 따로 적는다(위치, 사이즈, 가격, 정가, 품번). 택이 한 장이면 other_price_tags는 빈 목록이다.
14. 같은 항목이 한글 라벨과 영문 라벨에 모두 있는데 값이 서로 다르면, 한글 라벨에 적힌 값을 쓴다. 사진에 없는 값을 예시처럼 채우지 않는다."""

USER_PROMPT = "이 사진의 의류 택·라벨을 판독해 스키마에 맞춰 출력해."

MAX_SIDE = 1600


def _prepare_image(data: bytes) -> tuple[bytes, str]:
    """EXIF 회전 보정 + 긴 변 1600px로 축소 (토큰·지연 절약)."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue(), "image/jpeg"


# 작은 로컬 모델은 부위 이름을 택의 영문 그대로(LINING, Outshell1 등) 쓰는 일이 있어 코드로 한국어 표준명으로 맞춘다.
_PART_NAMES = [
    (("outshell", "outer shell", "shell", "outer", "겉감"), "겉감"),
    (("lining", "안감"), "안감"),
    (("filling", "padding", "insulation", "wadding", "충전재", "충전"), "충전재"),
    (("body", "main", "본체", "본판"), "본체"),
    (("pocket", "주머니"), "주머니감"),
    (("trim", "contrast", "배색"), "배색"),
]


def normalize_part(name: str) -> str:
    """'겉감 [SHELL]'·'Outshell2'·'lining' → '겉감'·'겉감2'·'안감' (번호는 유지)"""
    low = name.strip().lower()
    num = re.search(r"(\d+)\s*$", low)
    for keys, ko in _PART_NAMES:
        if any(k in low for k in keys):
            return ko + (num.group(1) if num else "")
    return name.strip()


def normalize_tag(tag: TagInfo) -> TagInfo:
    merged: dict[str, list] = {}
    for part in tag.composition:
        merged.setdefault(normalize_part(part.part), []).extend(part.fibers)
    # 같은 부위가 두 번(영문·한글 병기) 나오면 섬유 중복을 없앤다
    tag.composition = [
        CompositionPart(part=k, fibers=list({(f.fiber, f.percent): f for f in v}.values())) for k, v in merged.items()
    ]
    return tag


class _DownAnimal(BaseModel):
    korean_line: str | None = Field(None, description="한글로 적힌 충전재 줄(예: '충전재: ○○ 솜털 90%, ○○ 깃털 10%')을 그대로 옮긴 글자. 한글 충전재 표기가 없으면 null")
    down_animal: Literal["오리", "거위", "한글 표기 없음"] = Field(description="한글 표기에서 '솜털' 앞의 동물 이름")
    feather_animal: Literal["오리", "거위", "한글 표기 없음"] = Field(description="한글 표기에서 '깃털' 앞의 동물 이름")


_DOWN_Q = ("이 사진에서 한글로 적힌 충전재 줄만 보고, '솜털' 앞의 동물과 '깃털' 앞의 동물이 각각 '오리'인지 '거위'인지 답해. "
           "영문(DUCK, GOOSE) 표기는 무시하고 한글 글자만 본다. 한글 충전재 표기가 없으면 '한글 표기 없음'.")
_DOWN_FIBERS = ("오리솜털", "오리깃털", "거위솜털", "거위깃털")


def _crops(data: bytes) -> list[bytes]:
    """한글·영문 라벨이 좌우로 나란히 놓인 사진은 반쪽씩 잘라 한글 라벨만 따로 읽게 한다. 세로 사진은 통째로."""
    im = Image.open(io.BytesIO(data))
    w, h = im.size
    out = [data]
    if w >= h * 1.05:
        for box in ((0, 0, w // 2 + w // 20, h), (w // 2 - w // 20, 0, w, h)):
            buf = io.BytesIO()
            part = im.crop(box).convert("RGB")
            part = part.resize((part.width * 2, part.height * 2), Image.LANCZOS)  # 작은 한글 글자가 읽히도록 확대
            part.save(buf, "JPEG", quality=92)
            out.append(buf.getvalue())
    return out


def _fix_down_animal(tag: TagInfo, data: bytes, mime: str, model: str | None) -> TagInfo:
    """충전재(솜털·깃털)가 있는 택은 한글 라벨의 오리/거위를 좁은 질문으로 다시 읽어, 영문 표기와 다르면 한글을 따른다."""
    fills = [f for c in tag.composition if c.part == "충전재" for f in c.fibers]
    if not any(f.fiber in _DOWN_FIBERS for f in fills):
        return tag
    votes: dict[str, set[str]] = {"솜털": set(), "깃털": set()}
    for img in _crops(data):
        try:
            ans, _ = generate_structured("tag_extract", "너는 의류 택의 한글 글자를 읽는 도구다. 보이는 글자만 답한다.",
                                         [types.Part.from_bytes(data=img, mime_type=mime), _DOWN_Q], _DownAnimal, model=model)
        except Exception:
            continue
        line = ans.korean_line or ""
        for kind, animal in (("솜털", ans.down_animal), ("깃털", ans.feather_animal)):
            # 읽어 낸 한글 줄에 '동물+종류'가 실제로 있어야 인정한다 (지어낸 답 방지)
            if animal in ("오리", "거위") and re.search(rf"{animal}\s*{kind}", line):
                votes[kind].add(animal)
    changed = False
    for f in fills:
        for kind in ("솜털", "깃털"):
            if f.fiber.endswith(kind) and f.fiber in _DOWN_FIBERS and len(votes[kind]) == 1:
                want = next(iter(votes[kind])) + kind
                if want != f.fiber:
                    f.fiber, changed = want, True
    if changed:
        tag.warnings = [*tag.warnings, "영문 라벨과 한글 라벨 표기가 달라 한글 표기를 따랐어요"]
    return tag


def _drop_mixed_price(tag: TagInfo) -> TagInfo:
    """겹친 택에서 정가가 다른 택의 판매가와 같으면 섞여 읽은 값이므로 비우고 불확실 처리한다."""
    if tag.price and tag.price.original_krw and tag.other_price_tags:
        if any(o.amount_krw == tag.price.original_krw for o in tag.other_price_tags):
            tag.price.original_krw = None
            if "price.original_krw" not in tag.uncertain_fields:
                tag.uncertain_fields.append("price.original_krw")
    return tag


def extract_tag(image_bytes: bytes, model: str | None = None, fallback: bool = True) -> tuple[TagInfo, dict]:
    data, mime = _prepare_image(image_bytes)
    contents = [types.Part.from_bytes(data=data, mime_type=mime), USER_PROMPT]
    info, meta = generate_structured("tag_extract", SYSTEM_PROMPT, contents, TagInfo, model=model, fallback=fallback)
    tag = _drop_mixed_price(normalize_tag(info))
    return _fix_down_animal(tag, data, mime, model), meta
