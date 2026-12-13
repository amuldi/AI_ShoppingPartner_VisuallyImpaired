"""채팅 응답 시간을 여러 번 재서 평균·중앙값·95퍼센타일·최대를 낸다.

사용법: 서버를 켠 뒤  .venv/bin/python scripts/bench_latency.py http://127.0.0.1:8010 [반복 횟수]
(도구를 쓰지 않는 소재·세탁 질문을 섞어, 모델 호출 시간이 그대로 드러나게 한다.)
"""
import json
import statistics
import sys
import time
import urllib.request
import uuid

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010"
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
QS = ["면 소재는 보풀이 잘 생겨?", "울 코트는 어떻게 세탁해?", "폴리에스터가 많이 섞인 옷은 어때?", "여름에 입기 시원한 소재 뭐가 좋아?",
      "아크릴은 정전기가 심해?", "나일론 옷 세탁할 때 주의할 점 알려줘", "린넨은 구김이 많이 가?", "다운 패딩은 어떻게 보관해?",
      "캐시미어는 물세탁해도 돼?", "스판 소재는 오래 입으면 늘어나?"]
profile = {"height_cm": 182, "weight_kg": 78, "body_type": "어깨가 넓은 체형", "preferred_styles": ["츄리닝"], "preferred_fabrics": ["면"], "onboarded": True}
lat = []
for r in range(ROUNDS):
    for q in QS:
        body = json.dumps({"session_id": "lat-" + uuid.uuid4().hex[:6], "message": q, "user_profile": profile}).encode()
        t = time.perf_counter()
        urllib.request.urlopen(urllib.request.Request(BASE + "/api/chat", data=body, headers={"Content-Type": "application/json"}), timeout=180).read()
        lat.append(time.perf_counter() - t)
lat.sort()
p95 = lat[min(len(lat) - 1, int(len(lat) * 0.95))]
print(f"요청 {len(lat)}건  평균 {statistics.mean(lat):.1f}s  중앙값 {statistics.median(lat):.1f}s  95% {p95:.1f}s  최대 {lat[-1]:.1f}s  30초 초과 {sum(x > 30 for x in lat)}건")
