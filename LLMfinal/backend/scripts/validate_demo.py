"""시연 전 종합 검증: 페이지·채팅·택 판독·평가·옷 분석·음성 합성과 말투 일관성.
사용 (LLMfinal/backend 에서): python3 scripts/validate_demo.py <서버 주소> [반복횟수]
  예) python3 scripts/validate_demo.py http://127.0.0.1:8010 1"""
import json, re, sys, time, uuid, urllib.request, urllib.parse, urllib.error
import mimetypes, os

BASE = sys.argv[1].rstrip("/")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))  # LLMfinal
fails, warns = [], []

FORMAL = re.compile(r"[가-힣]+(습니다|입니다|합니다|됩니다|십시오|습니까)(?=[\s.,!?]|$)")
HANJA = re.compile(r"[㐀-鿿぀-ヿ]")
LATIN = re.compile(r"[A-Za-z]{3,}")  # 모델명·브랜드 외 영어 단어 노출 점검(경고만)
MD = re.compile(r"[*#`]|^\s*[-•]\s", re.M)
BANMAL = re.compile(r"[가-힣]+(한다|했다|이다|있다|없다|된다|좋다)(?=[.!?]|$)")


def req(path, data=None, method=None, headers=None, timeout=240):
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
    t = time.time()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read(), time.time() - t, resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.time() - t, e.headers
    except Exception as e:
        return 0, str(e).encode(), time.time() - t, {}


def post_json(path, obj, timeout=240):
    return req(path, json.dumps(obj).encode(), "POST", {"content-type": "application/json"}, timeout)


def multipart(fields, files):
    b = "----v" + uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, (name, data) in files.items():
        out += (f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                f'Content-Type: {mimetypes.guess_type(name)[0] or "image/jpeg"}\r\n\r\n').encode() + data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return out, {"content-type": f"multipart/form-data; boundary={b}"}


def check_text(label, text):
    probs = []
    if FORMAL.search(text): probs.append("합니다체:" + FORMAL.search(text).group(0))
    if BANMAL.search(text): probs.append("반말:" + BANMAL.search(text).group(0))
    if HANJA.search(text): probs.append("한자/일본어")
    if MD.search(text): probs.append("마크다운기호")
    if LATIN.search(text): warns.append(f"[영어단어] {label}: {LATIN.findall(text)[:4]}")
    if len(text.strip()) < 8 and not label.startswith("tag-summary"): probs.append("너무 짧음")
    if probs: fails.append(f"[말투/형식] {label}: {probs} :: {text[:90]}")
    return not probs


def ok(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond: fails.append(msg)


print("== 1. 서버·화면")
s, b, t, _ = req("/health", timeout=30)
h = json.loads(b) if s == 200 else {}
ok(s == 200 and h.get("ok"), f"health {s}")
ok(all(h.get("available", {}).values()), f"모델 사용 가능 {h.get('available')}")
ok(h.get("price_search") and h.get("tts"), f"가격검색/TTS 사용 가능 {h.get('price_search')},{h.get('tts')}")
s, b, _, hd = req("/", timeout=30)
ok(s == 200 and b"<html" in b.lower(), f"/ 페이지 {s}")
js = re.findall(rb'src="(/_expo/[^"]+\.js)"', b)
ok(bool(js), f"JS 번들 링크 {len(js)}개")
for p in js[:2]:
    s2, b2, _, _ = req(p.decode(), timeout=30)
    ok(s2 == 200 and len(b2) > 1000, f"번들 {p.decode()[-30:]} {s2} {len(b2)//1024}KB")
for route in ["/chat", "/history", "/settings"]:
    s2, b2, _, _ = req(route, timeout=30)
    ok(s2 == 200 and b"<html" in b2.lower(), f"{route} {s2}")

print("== 2. 채팅 (시연 질문 + 변형)")
profile = {"height_cm": 182, "weight_kg": 78, "body_type": "어깨가 넓은 체형", "preferred_styles": ["츄리닝", "편한 옷"], "preferred_fabrics": ["면"], "onboarded": True}
questions = [
    "안녕", "면 100% 니트는 보풀이 잘 생겨?", "울 100% 코트는 어떻게 세탁해?",
    "폴리에스터가 많이 섞인 옷은 어때?", "요즘 무신사에서 인기 있는 니트 추천해줘",
    "노스페이스 경량패딩 25만 원인데 온라인에선 얼마야?", "여름에 입기 시원한 소재 뭐가 좋아?",
    "내 체형에 어울리는 바지 추천해줘", "아크릴 소재는 정전기 심해?", "나일론 옷 세탁할 때 주의할 점 알려줘",
    "예산 10만 원으로 살만한 후드티 알려줘", "고마워",
]
sess = "val-" + uuid.uuid4().hex[:6]
lat = []
for q in questions:
    s, b, t, _ = post_json("/api/chat", {"session_id": sess, "message": q, "user_profile": profile})
    if s != 200:
        ok(False, f"chat '{q}' → HTTP {s} {b[:120]}"); continue
    d = json.loads(b); lat.append(t)
    good = check_text(f"chat '{q}'", d["reply"])
    sp = " ".join(d["speech"])
    ok(bool(d["speech"]) and d["model"], f"chat '{q}' {t:.1f}s {'OK톤' if good else 'BAD톤'} → {d['reply'][:70]}")
print(f"   채팅 지연 평균 {sum(lat)/len(lat):.1f}s, 최대 {max(lat):.1f}s")
if lat and max(lat) > 40: fails.append(f"[지연] 채팅 최대 {max(lat):.1f}s")

print("== 3. 스타일 변경 → 제안 → 동의/거절")
for phr in ["요즘은 깔끔한 셔츠랑 슬랙스가 좋네", "요즘 정장 스타일 옷 찾고 있어", "셔츠랑 슬랙스 추천해줘"]:
    sess2 = "val-" + uuid.uuid4().hex[:6]
    s, b, t, _ = post_json("/api/chat", {"session_id": sess2, "message": phr, "user_profile": profile})
    d = json.loads(b) if s == 200 else {}
    check_text("style-change", d.get("reply", ""))
    pu = d.get("profile_update") or {}
    ok(s == 200 and pu.get("action") == "propose" and "업데이트할까요" in d.get("reply", ""), f"'{phr}' → {pu.get('action')} {t:.1f}s :: ...{d.get('reply','')[-70:]}")
    if pu.get("action") == "propose":
        for ans, want in [("응 업데이트해 줘", "saved"), ("아니 그냥 이번만", "dismissed")]:
            s, b, t, _ = post_json("/api/chat", {"session_id": sess2, "message": ans, "user_profile": profile, "pending_profile_update": pu["profile"]})
            d2 = json.loads(b) if s == 200 else {}
            a2 = (d2.get("profile_update") or {}).get("action")
            check_text("style-answer", d2.get("reply", ""))
            ok(a2 == want, f"   '{ans}' → {a2} (기대 {want}) :: {d2.get('reply','')[:60]}")
# 취향이 같은 스타일이면 제안하지 않아야 함
s, b, t, _ = post_json("/api/chat", {"session_id": "val-" + uuid.uuid4().hex[:6], "message": "편한 후드티 추천해줘", "user_profile": profile})
d = json.loads(b) if s == 200 else {}
ok(s == 200 and (d.get("profile_update") or {}).get("action") != "propose", f"같은 취향이면 제안 안 함 → {(d.get('profile_update') or {}).get('action')}")

print("== 4. 택 판독 → 평가 → 채팅")
for img in ["data/tags/demo/price_northface.jpg", "data/tags/demo/price_8seconds.jpg", "data/tags/web_ko/ko_03.jpg"]:
    data = open(os.path.join(ROOT, img), "rb").read()
    body, hdr = multipart({}, {"image": (os.path.basename(img), data)})
    s, b, t, _ = req("/api/tags/extract", body, "POST", hdr, timeout=240)
    if s != 200:
        ok(False, f"택 판독 {img} → {s} {b[:150]}"); continue
    d = json.loads(b)
    for line in d["speech"]: check_text(f"tag-summary {img}", line)
    ok(True, f"택 판독 {os.path.basename(img)} {t:.1f}s {d['meta'].get('model')} → {' / '.join(d['speech'])[:100]}")
    s, b, t, _ = post_json("/api/evaluate", {"tag": d["tag"], "prefs": {"budget_krw": 300000, "my_sizes": ["L"]}})
    if s != 200:
        ok(False, f"평가 {img} → {s} {b[:150]}"); continue
    e = json.loads(b)
    for line in e["speech"]: check_text(f"evaluate {img}", line)
    ok(True, f"평가 {t:.1f}s → {' / '.join(e['speech'])[:110]}")
    s, b, t, _ = post_json("/api/chat", {"session_id": "val-" + uuid.uuid4().hex[:6], "message": "이 옷 사도 될까?",
                                          "current_tag": d["tag"], "current_evaluation": e["score"], "user_profile": profile})
    c = json.loads(b) if s == 200 else {}
    check_text(f"chat-with-tag {img}", c.get("reply", ""))
    ok(s == 200, f"택 기반 채팅 {t:.1f}s → {c.get('reply','')[:80]}")

print("== 5. 옷 사진 분석")
for g in ["garment_01.jpg", "garment_02.jpg"]:
    data = open(os.path.join(ROOT, "data/garments/web", g), "rb").read()
    body, hdr = multipart({"question": "이 옷 어떤 옷이야? 나한테 어울릴까?", "user_profile": json.dumps(profile, ensure_ascii=False)},
                          {"image": (g, data)})
    s, b, t, _ = req("/api/garment/analyze", body, "POST", hdr, timeout=240)
    if s != 200:
        ok(False, f"옷 분석 {g} → {s} {b[:150]}"); continue
    d = json.loads(b)
    check_text(f"garment {g}", d["reply"])
    ok(True, f"옷 분석 {g} {t:.1f}s → {d['reply'][:100]}")

print("== 6. 음성 합성 (고정 안내문 + 합니다체 입력도 해요체로 읽히는지)")
phrases = ["확인하고 있습니다", "말씀을 알아듣지 못했습니다. 마이크를 누르고 다시 말해 주세요",
           "아직 확인하고 있습니다", "소리가 들어오지 않았습니다. 마이크를 누르고, 휴대폰에 가까이 대고 말해 주세요",
           "안녕하세요, AI 쇼핑 파트너입니다. 처음 오셨네요."]
for ph in phrases:
    s, b, t, hd = req("/api/tts?" + urllib.parse.urlencode({"text": ph}), timeout=60)
    ok(s == 200 and len(b) > 3000 and (b[:3] == b"ID3" or b[0] == 0xFF), f"TTS '{ph[:22]}' {s} {len(b)}B {t:.1f}s")

print("\n=== 요약 ===")
for w in warns: print("경고:", w)
print(f"실패 {len(fails)}건")
for f in fails: print(" -", f)
sys.exit(1 if fails else 0)
