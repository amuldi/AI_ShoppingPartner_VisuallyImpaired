#!/bin/bash
# 발표용 휴대폰 시연: 맥에서 서버를 켜고 임시 HTTPS 주소(QR코드)로 휴대폰에서 접속한다.
#   사용: bash backend/scripts/phone_demo.sh          (웹 빌드가 없으면 자동으로 만든다)
#         bash backend/scripts/phone_demo.sh --build  (앱 코드를 고친 뒤 웹 빌드를 다시 만들 때)
# Ctrl+C로 끄면 임시 주소도 사라진다. 켤 때마다 주소가 바뀌므로 QR을 다시 찍으면 된다.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG="$ROOT/backend/.phone_demo"; mkdir -p "$LOG"
PIDS=()
cleanup() { echo; echo "[종료] 임시 주소를 닫습니다."; for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; exit 0; }
trap cleanup INT TERM

command -v cloudflared >/dev/null || { echo "cloudflared가 없습니다: brew install cloudflared"; exit 1; }

# 1) 모델 연결: 기본은 Gemini API라 연결할 것이 없다. 로컬 Qwen(MOTI_MODEL_*)을 쓸 때만 엘리스 터널을 연다.
USE_LOCAL=$(cd "$ROOT/backend" && .venv/bin/python -c "from app.config import TASK_MODELS as T; print(int(any(not m.startswith('gemini') for m in T.values())))")
if [ "$USE_LOCAL" = "1" ]; then
  if ! curl -sf --max-time 5 http://127.0.0.1:11435/api/version >/dev/null; then
    echo "[1/4] 엘리스 GPU 터널 연결 중..."
    bash "$ROOT/backend/scripts/elice_tunnel.sh" > "$LOG/elice_tunnel.log" 2>&1 &
    PIDS+=($!)
    for _ in $(seq 1 20); do curl -sf --max-time 3 http://127.0.0.1:11435/api/version >/dev/null && break; sleep 1; done
  fi
  curl -sf --max-time 5 http://127.0.0.1:11435/api/version >/dev/null \
    && echo "[1/4] 엘리스 GPU 연결 OK" \
    || { echo "[1/4] 엘리스 GPU에 연결할 수 없습니다. ($LOG/elice_tunnel.log)"; cleanup; }
else
  grep -q '^GEMINI_API_KEY=.\+' "$ROOT/.env" 2>/dev/null \
    && echo "[1/4] Gemini API 키 확인 OK" \
    || { echo "[1/4] $ROOT/.env 에 GEMINI_API_KEY가 없습니다 (.env.example 참고)"; cleanup; }
fi

# 2) 웹 빌드
if [ "${1:-}" = "--build" ] || [ ! -f "$ROOT/app/dist/index.html" ]; then
  echo "[2/4] 웹 빌드 만드는 중 (1~2분)..."
  (cd "$ROOT/app" && npx expo export -p web --output-dir dist > "$LOG/web_build.log" 2>&1) \
    || { echo "웹 빌드 실패: $LOG/web_build.log"; cleanup; }
fi
echo "[2/4] 웹 빌드 OK"

# 3) 백엔드 (이미 웹 빌드를 제공하는 서버가 떠 있으면 그대로 쓴다)
if curl -sf --max-time 3 http://127.0.0.1:8010/ | grep -q "<html"; then
  echo "[3/4] 서버 이미 실행 중 (8010)"
else
  OLD=$(lsof -ti tcp:8010 -sTCP:LISTEN 2>/dev/null)
  [ -n "$OLD" ] && { echo "[3/4] 예전 버전 서버(8010)를 끄고 다시 켭니다."; kill $OLD; sleep 2; }
  (cd "$ROOT/backend" && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8010 > "$LOG/server.log" 2>&1) &
  PIDS+=($!)
  for _ in $(seq 1 30); do curl -sf --max-time 2 http://127.0.0.1:8010/health >/dev/null && break; sleep 1; done
  curl -sf http://127.0.0.1:8010/health >/dev/null && echo "[3/4] 서버 시작 OK" || { echo "서버 시작 실패: $LOG/server.log"; cleanup; }
fi

# 로컬 Qwen이면 첫 요청이 모델을 GPU에 올리느라 오래 걸리므로 미리 한 번 깨운다.
[ "$USE_LOCAL" = "1" ] && curl -s --max-time 120 http://127.0.0.1:11435/api/generate -d '{"model":"qwen3.5:4b","prompt":"hi","stream":false,"think":false,"options":{"num_predict":1}}' >/dev/null &

# 4) 임시 HTTPS 주소
echo "[4/4] 임시 HTTPS 주소 만드는 중..."
: > "$LOG/cloudflared.log"
# 학교·공용 와이파이는 UDP(QUIC)를 막는 경우가 많아 TCP(http2)로 연결한다.
cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8010 > "$LOG/cloudflared.log" 2>&1 &
PIDS+=($!)
URL=""
for _ in $(seq 1 40); do
  URL=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG/cloudflared.log" | head -1)
  [ -n "$URL" ] && break; sleep 1
done
[ -z "$URL" ] && { echo "주소를 만들지 못했습니다: $LOG/cloudflared.log"; cleanup; }
# 주소는 연결 전에 먼저 나오므로, Cloudflare와 실제로 연결될 때까지 기다린다.
for _ in $(seq 1 40); do grep -q "Registered tunnel connection" "$LOG/cloudflared.log" && break; sleep 1; done
grep -q "Registered tunnel connection" "$LOG/cloudflared.log" \
  || { echo "Cloudflare에 연결하지 못했습니다(네트워크 차단?): $LOG/cloudflared.log"; cleanup; }

QR="$(npm root -g)/npm/node_modules/qrcode-terminal"
echo
echo "휴대폰 카메라로 QR을 찍거나 주소를 여세요 (Android Chrome / iPhone Safari):"
[ -d "$QR" ] && node -e "require('$QR').generate(process.argv[1], {small: true})" "$URL"
echo "  $URL"
echo
echo "끄려면 Ctrl+C"
wait
