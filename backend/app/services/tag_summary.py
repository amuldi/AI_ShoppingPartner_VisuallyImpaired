"""TagInfo → 음성 안내 문장.

LLM이 아니라 코드로 만든다. 판독된 값을 그대로 읽어 주기만 하므로
요약 단계에서 숫자가 바뀌거나 정보가 지어질 위험이 없다.
"""
from app.schemas import Readability, TagInfo


def _won(n: int) -> str:
    return f"{n:,}원"


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def summarize_tag(tag: TagInfo) -> list[str]:
    """화면에 한 줄씩 보여 주고 순서대로 읽을 문장 목록."""
    lines: list[str] = []

    if tag.readability == Readability.poor:
        return ["택을 거의 읽지 못했습니다. 택을 펴서 가까이, 밝은 곳에서 다시 찍어 주세요."]

    head = " ".join(x for x in [tag.brand, tag.product_name] if x)
    if head:
        lines.append(head)

    if tag.price and tag.price.amount_krw:
        s = f"가격 {_won(tag.price.amount_krw)}"
        if tag.price.original_krw and tag.price.original_krw > tag.price.amount_krw:
            pct = round((1 - tag.price.amount_krw / tag.price.original_krw) * 100)
            s = f"정가 {_won(tag.price.original_krw)}에서 {pct}퍼센트 할인된 {_won(tag.price.amount_krw)}"
        lines.append(s)

    if tag.size and (tag.size.label or tag.size.body):
        s = f"사이즈 {tag.size.label}" if tag.size.label else "사이즈"
        b = tag.size.body
        if b:
            parts = [
                f"{name} {_num(v)}센티" for name, v in
                [("가슴둘레", b.chest_cm), ("허리둘레", b.waist_cm), ("엉덩이둘레", b.hip_cm), ("키", b.height_cm)]
                if v
            ]
            if parts:
                s += ", 입는 사람 기준 " + ", ".join(parts)
        lines.append(s)

    if tag.color:
        lines.append(f"색상 표기 {tag.color}")
    if tag.other_price_tags:
        lines.append("가격택이 여러 장 겹쳐 보여요. 위에서 읽은 건 맨 앞 택이에요.")
        for o in tag.other_price_tags:
            bits = [x for x in [o.position, f"사이즈 {o.size_label}" if o.size_label else None,
                                f"가격 {_won(o.amount_krw)}" if o.amount_krw else None] if x]
            if bits:
                lines.append("다른 택: " + ", ".join(bits))
        lines.append("정확하게 확인하려면 택을 한 장씩 따로 찍어 주세요.")

    for part in tag.composition:
        fibers = ", ".join(
            f"{f.fiber} {_num(f.percent)}퍼센트" if f.percent is not None else f.fiber for f in part.fibers
        )
        lines.append(f"{part.part}: {fibers}" if part.part != "본체" else f"소재: {fibers}")

    if tag.care:
        lines.append("관리: " + ", ".join(c.instruction for c in tag.care))
    if tag.warnings:
        lines.append("주의: " + ", ".join(tag.warnings))
    if tag.country_of_origin:
        lines.append(f"제조국 {tag.country_of_origin}")

    if tag.readability == Readability.partial or tag.uncertain_fields:
        lines.append("일부 정보는 잘 보이지 않아 확실하지 않습니다.")
    if not lines:
        lines.append("택에서 읽을 수 있는 정보가 없습니다. 다른 면을 찍어 주세요.")
    return lines
