"""말투를 '~해요'체 하나로 통일하고, 모델이 섞어 내는 한자·기호를 걷어 낸다.

작은 LLM은 같은 지시에도 '~합니다'체와 '~해요'체를 번갈아 쓰고 가끔 한자를 섞는다.
프롬프트로 한 번 막고, 여기서 결정적으로 한 번 더 고쳐서 항상 같은 말투가 나오게 한다.
앱(app/src/lib/tone.ts)에도 같은 규칙이 있어 앱의 고정 안내문까지 같은 말투로 읽는다.
"""
import re

_BASE = 0xAC00
_END = r"(?=[\s.,!?…~)\"'”’]|$)"

_B_REGULAR = set("좁잡입씹접뽑")  # 받침 ㅂ이지만 불규칙이 아닌 어간(좁다·잡다·입다…)
_JONG_B, _JONG_SS = 17, 20
# 중성(모음) 번호: ㅏ0 ㅐ1 ㅓ4 ㅔ5 ㅕ6 ㅗ8 ㅘ9 ㅙ10 ㅚ11 ㅜ13 ㅝ14 ㅡ18 ㅣ20
_A, _AE, _EO, _E, _YEO, _O, _WA, _WAE, _OE, _U, _WO, _EU, _I = 0, 1, 4, 5, 6, 8, 9, 10, 11, 13, 14, 18, 20


def _split(ch: str) -> tuple[int, int, int]:
    code = ord(ch) - _BASE
    return code // 588, (code % 588) // 28, code % 28


def _join(cho: int, jung: int, jong: int = 0) -> str:
    return chr(_BASE + cho * 588 + jung * 28 + jong)


def _contract(stem: str) -> str:
    """받침 없는 어간 + 아/어요 → 줄여 쓴 해요체 (가→가요, 보→봐요, 주→줘요, 크→커요, 마시→마셔요)."""
    cho, jung, _ = _split(stem)
    if jung in (_A, _AE, _EO, _E):
        return stem + "요"
    table = {_O: _WA, _U: _WO, _EU: _EO, _I: _YEO, _OE: _WAE}
    if jung in table:
        return _join(cho, table[jung]) + "요"
    return stem + "어요"


def _seumnida(m: re.Match) -> str:
    syl = m.group(1)
    cho, jung, jong = _split(syl)
    if jong == _JONG_SS:  # 했·었·겠·갔·있 … 은 항상 '어요'
        return syl + "어요"
    if jong == _JONG_B and syl not in _B_REGULAR:  # ㅂ 불규칙: 부드럽→부드러워, 춥→추워, 돕→도와
        return _join(cho, jung) + ("와요" if jung == _O else "워요")
    return syl + ("아요" if jung in (_A, _O) else "어요")


def _ibnida(m: re.Match) -> str:
    prev = m.group(1)
    if prev and "가" <= prev <= "힣" and _split(prev)[2] == 0:
        return prev + "예요"
    return prev + "이에요"


def _bform(m: re.Match) -> str:
    syl = m.group(1)
    cho, jung, jong = _split(syl)
    if jong != _JONG_B:
        return m.group(0)
    irregular = {"듭": "들어요", "압": "알아요", "엽": "열어요", "팝": "팔아요"}  # ㄹ 탈락 어간
    if syl in irregular:
        return irregular[syl]
    return _contract(_join(cho, jung))


_RULES: list[tuple[re.Pattern, object]] = [
    (re.compile(r"([가-힣]*)십시오" + _END), r"\1세요"),
    (re.compile(r"드리겠[습]니[다까]" + _END), "드릴게요"),
    (re.compile(r"보입니[다까]" + _END), "보여요"),
    (re.compile(r"(?<!마)십니[다까]" + _END), "세요"),  # 하십니다→하세요 (마십니다는 아래에서 마셔요)
    (re.compile(r"아닙니[다까]" + _END), "아니에요"),
    (re.compile(r"([가-힣A-Za-z0-9%]?)입니[다까]" + _END), _ibnida),
    (re.compile(r"합니[다까]" + _END), "해요"),
    (re.compile(r"됩니[다까]" + _END), "돼요"),
    (re.compile(r"([가-힣])습니[다까]" + _END), _seumnida),
    (re.compile(r"([가-힣])니[다까]" + _END), _bform),
]

_HANJA_CH = "㐀-䶿一-鿿぀-ヿ豈-﫿"
_HANJA_PAREN = re.compile(rf"[{_HANJA_CH}]+\s*\(([^)]*)\)")
_HANJA = re.compile(rf"[{_HANJA_CH}]+")
_MD = re.compile(r"[*_`#]+|^\s*[-•·]\s+", re.M)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")


def to_haeyo(text: str) -> str:
    """합쇼체를 해요체로 바꾸고 한자·이모지·마크다운 기호를 제거한다. 이미 해요체면 그대로 둔다."""
    if not text:
        return text
    t = _HANJA_PAREN.sub(r"\1", text)  # 干洗(화학세탁) → 화학세탁
    t = _HANJA.sub("", t)
    t = _EMOJI.sub("", t)
    t = _MD.sub("", t)
    for pat, repl in _RULES:
        t = pat.sub(repl, t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


_NUM_UNIT = re.compile(r"(\d)\s+(만|천|억)(?=\s*원|\s*명|\s|$|[,.])")
_FOREIGN_WORD = re.compile(r"\b[a-z]{5,}\b")  # 소문자 영어 단어(모델이 섞어 내는 prolonged 같은 것)


def clean_llm_text(text: str) -> str:
    """모델이 직접 쓴 자유 문장용: 말투 통일 + 숫자 띄어쓰기 + 섞여 나온 영어 단어 제거."""
    t = to_haeyo(text)
    t = _NUM_UNIT.sub(r"\1\2", t)  # '25 만 원' → '25만 원'
    t = _FOREIGN_WORD.sub("", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+([.,!?])", r"\1", t)
    return t.strip()


# 모델이 답변 대신 자기 점검 문구(규칙 준수 체크리스트 등)를 그대로 출력하는 경우가 드물게 있다.
_META_LEAK = re.compile(r"규칙\s*준수|체크\s*리스트|답변\s*규칙|첫\s*문장에\s*결론|해요\s*체\s*통일|지시\s*사항|시스템\s*프롬프트|알리고\s*자연스럽게\s*마무리|답변을\s*작성(?:한다|하겠)|사용자에게\s*.{0,12}(?:알린다|전달한다)")


def has_meta_leak(text: str) -> bool:
    """음성으로 읽으면 안 되는 내부 점검·지시 문구가 섞였는지."""
    return bool(_META_LEAK.search(text or ""))
