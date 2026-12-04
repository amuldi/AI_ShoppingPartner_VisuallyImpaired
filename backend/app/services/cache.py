"""시연용 결과 저장소.

Gemini 무료 등급은 모델당 하루 20회 한도가 있고 과부하로 응답이 없을 때도 있다.
시연이 끊기지 않도록 성공한 결과를 저장해 두었다가 다시 쓴다.

MOTI_CACHE_MODE
  fallback (기본) 실제 호출 먼저, 실패하면 저장된 결과
  prefer          저장된 결과 먼저(녹화용: 빠르고 매번 같음), 없으면 실제 호출
  off             저장된 결과를 쓰지 않음(평가 실험용)

같은 사진 판정: 파일 SHA-256이 같거나, 이미지 dHash(64비트) 해밍 거리가 DHASH_MAX 이하.
점수는 저장하지 않는다 — 품질 판정·최저가만 저장하고 점수는 지금 설정으로 코드가 다시 계산한다.
"""
import hashlib
import io
import json
import os
import threading

from PIL import Image, ImageOps

from app.config import DATA_DIR

MODE = os.environ.get("MOTI_CACHE_MODE", "fallback")
CACHE_DIR = DATA_DIR / "cache"
DHASH_MAX = 6
_lock = threading.Lock()


def _path(kind: str):
    return CACHE_DIR / f"{kind}.json"


def _load(kind: str) -> dict:
    p = _path(kind)
    return json.loads(p.read_text()) if p.exists() else {}


def _save(kind: str, key: str, value: dict):
    with _lock:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        data = _load(kind)
        data[key] = value
        _path(kind).write_text(json.dumps(data, ensure_ascii=False))


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def dhash(image_bytes: bytes) -> int:
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("L").resize((9, 8))
    px = list(im.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def content_key(obj) -> str:
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode())


# ── 택 판독 ──
def put_extract(image_bytes: bytes, tag: dict, meta: dict):
    _save("extract", sha(image_bytes), {"dhash": dhash(image_bytes), "tag": tag, "meta": meta})


def get_extract(image_bytes: bytes) -> dict | None:
    data = _load("extract")
    hit = data.get(sha(image_bytes))
    if hit:
        return hit
    try:
        h = dhash(image_bytes)
    except Exception:
        return None
    best = min(data.values(), key=lambda v: bin(v["dhash"] ^ h).count("1"), default=None)
    if best and bin(best["dhash"] ^ h).count("1") <= DHASH_MAX:
        return best
    return None


# ── 품질 판정 (택 내용 + 옷 종류 기준) ──
def quality_key(tag: dict, garment: str | None) -> str:
    return content_key({"composition": tag.get("composition"), "care": tag.get("care"),
                        "warnings": tag.get("warnings"), "product_name": tag.get("product_name"), "g": garment})


def put_quality(key: str, quality: dict):
    _save("quality", key, quality)


def get_quality(key: str) -> dict | None:
    return _load("quality").get(key)


# ── 최저가 (브랜드 + 품번) ──
def price_key(brand: str | None, code: str | None) -> str:
    return f"{brand or ''}|{code or ''}"


def put_price(key: str, price: dict):
    _save("price", key, price)


def get_price(key: str) -> dict | None:
    return _load("price").get(key)
