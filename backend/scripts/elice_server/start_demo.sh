#!/bin/bash
# 엘리스 인스턴스 ~/workdir/shop 에서 앱 전체(Qwen + 서버 + 웹 화면 + 임시 HTTPS 주소)를 켠다.
#   사용: bash ~/workdir/shop/start_demo.sh        → 마지막 줄에 휴대폰용 https 주소를 출력한다
#   끄기: bash ~/workdir/shop/stop_demo.sh
# 이미 켜져 있으면 서버와 주소를 새로 시작한다(주소는 켤 때마다 바뀐다).
D="$(cd "$(dirname "$0")" && pwd)"      # ~/workdir/shop
Z="$(dirname "$D")"                      # ~/workdir
LOG="$D/logs"; mkdir -p "$LOG"

# 1) Ollama (Qwen)
if ! curl -sf --max-time 3 127.0.0.1:11434/api/version >/dev/null; then
  bash "$Z/start_ollama.sh" >/dev/null 2>&1
  for _ in $(seq 1 30); do curl -sf --max-time 2 127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
fi
curl -sf --max-time 3 127.0.0.1:11434/api/version >/dev/null || { echo "Ollama를 켜지 못했습니다 ($Z/logs/ollama.log)"; exit 1; }

# 2) 예전에 켠 서버·터널 정리
pkill -f "$D/venv/bin/uvicorn" 2>/dev/null
pkill -f "$Z/bin/cloudflared" 2>/dev/null
sleep 1

# 3) 앱 서버 (웹 화면 app/dist 도 함께 제공)
cd "$D/backend" || exit 1
MOTI_OLLAMA_URL=http://127.0.0.1:11434 \
  nohup setsid "$D/venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8010 > "$LOG/server.log" 2>&1 < /dev/null &
for _ in $(seq 1 40); do curl -sf --max-time 2 127.0.0.1:8010/health >/dev/null && break; sleep 1; done
curl -sf --max-time 3 127.0.0.1:8010/health >/dev/null || { echo "서버를 켜지 못했습니다 ($LOG/server.log)"; exit 1; }

# 4) 모델·임베딩을 미리 GPU에 올려 첫 질문이 느리지 않게 한다 (끝날 때까지 기다린다)
curl -s --max-time 240 127.0.0.1:11434/api/generate \
  -d '{"model":"qwen3.5:4b","prompt":"hi","stream":false,"think":false,"keep_alive":"24h","options":{"num_predict":1}}' >/dev/null 2>&1
curl -s --max-time 60 127.0.0.1:11434/api/embed \
  -d '{"model":"qwen3-embedding:0.6b","input":["워밍업"],"keep_alive":"24h"}' >/dev/null 2>&1
# 실제 채팅 경로(도구 호출 포함)도 한 번 돌려 둔다
curl -s --max-time 120 -X POST 127.0.0.1:8010/api/chat -H 'content-type: application/json' \
  -d '{"session_id":"warmup","message":"면 소재 보풀 알려줘"}' >/dev/null 2>&1

# 5) 임시 HTTPS 주소 (학교 망 등 UDP 차단 대비 http2/TCP)
#    Cloudflare가 짧은 시간에 너무 많이 만들면 429로 거절하므로, 그럴 땐 기다렸다가 다시 시도한다.
URL=""
for attempt in $(seq 1 8); do
  pkill -f "$Z/bin/cloudflared" 2>/dev/null; sleep 1
  : > "$LOG/cloudflared.log"
  nohup setsid "$Z/bin/cloudflared" tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8010 \
    > "$LOG/cloudflared.log" 2>&1 < /dev/null &
  for _ in $(seq 1 45); do
    URL=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG/cloudflared.log" | head -1)
    [ -n "$URL" ] && grep -q "Registered tunnel connection" "$LOG/cloudflared.log" && break 2
    grep -q "provisioning failed" "$LOG/cloudflared.log" && break
    sleep 1
  done
  URL=""
  sleep $((attempt * 15))   # 15초, 30초, 45초 … 간격을 늘려 가며 재시도
done
[ -n "$URL" ] || { echo "임시 주소를 만들지 못했습니다 ($LOG/cloudflared.log) — 몇 분 뒤 다시 실행해 보세요"; exit 1; }
echo "$URL" > "$D/URL.txt"
echo "$URL"
