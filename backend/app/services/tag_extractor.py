"""VLM 기반 택 정보 추출 (이미지 → TagInfo JSON)."""
import io

from google.genai import types
from PIL import Image, ImageOps

from app.schemas import TagInfo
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
8. 여러 언어로 같은 내용이 반복되면 한국어(없으면 영어) 기준으로 한 번만 적는다."""

USER_PROMPT = "이 사진의 의류 택·라벨을 판독해 스키마에 맞춰 출력해."

MAX_SIDE = 1600


def _prepare_image(data: bytes) -> tuple[bytes, str]:
    """EXIF 회전 보정 + 긴 변 1600px로 축소 (토큰·지연 절약)."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue(), "image/jpeg"


def extract_tag(image_bytes: bytes, model: str | None = None, fallback: bool = True) -> tuple[TagInfo, dict]:
    """fallback=True면 과부하(503/429) 시 대체 모델로 넘어간다. 평가 실험에서는 False로 고정한다."""
    data, mime = _prepare_image(image_bytes)
    contents = [types.Part.from_bytes(data=data, mime_type=mime), USER_PROMPT]
    # 택 판독은 깊은 추론보다 정확한 전사가 중요하다. 지연을 줄이려고 thinking을 낮게 둔다.
    return generate_structured("tag_extract", SYSTEM_PROMPT, contents, TagInfo, model=model, fallback=fallback)
