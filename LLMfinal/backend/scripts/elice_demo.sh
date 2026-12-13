#!/bin/bash
# 앱 전체를 엘리스 인스턴스(~/workdir/shop)에서 돌리고, 맥에서는 주소(QR)만 받아 온다. 맥은 꺼도 된다.
#   bash backend/scripts/elice_demo.sh          → 엘리스에서 앱을 켜고 휴대폰용 https 주소 + QR 출력
#   bash backend/scripts/elice_demo.sh url      → 지금 켜져 있는 주소 + QR 다시 보기
#   bash backend/scripts/elice_demo.sh stop     → 엘리스의 앱·임시 주소 끄기
#   bash backend/scripts/elice_demo.sh deploy   → 코드/웹 화면을 고친 뒤 엘리스로 다시 올리고 켜기
#   bash backend/scripts/elice_demo.sh log      → 엘리스 서버 로그 보기 (휴대폰 음성 인식 기록 등)
# (엘리스 터미널에서 직접 켜려면: bash ~/workdir/shop/start_demo.sh)
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
KEY="${ELICE_KEY:-$HOME/.ssh/elice_key}"
HOST="${ELICE_HOST:?ELICE_HOST(엘리스 SSH 터널 호스트)를 환경변수로 지정하세요}"
PORT="${ELICE_PORT:?ELICE_PORT(엘리스 SSH 터널 포트)를 환경변수로 지정하세요}"
SSH=(ssh -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 -p "$PORT" "elicer@$HOST")
REMOTE='$HOME/workdir/shop'

show() {
  local URL="$1" QR; QR="$(npm root -g 2>/dev/null)/npm/node_modules/qrcode-terminal"
  echo; echo "휴대폰 카메라로 QR을 찍거나 주소를 여세요 (Android Chrome / iPhone Safari):"
  [ -d "$QR" ] && node -e "require('$QR').generate(process.argv[1], {small: true})" "$URL"
  echo "  $URL"; echo
}

case "${1:-start}" in
  deploy)
    echo "[deploy] 코드와 웹 화면을 엘리스로 올립니다..."
    (cd "$ROOT/app" && npx expo export -p web --output-dir dist >/dev/null 2>&1) || { echo "웹 빌드 실패"; exit 1; }
    (cd "$ROOT" && COPYFILE_DISABLE=1 tar czf - --exclude='__pycache__' --exclude='gemini_archive' \
       backend/app backend/requirements.txt app/dist data/knowledge data/cache) | "${SSH[@]}" "tar xzf - -C $REMOTE" 2>/dev/null
    cat "$ROOT/backend/scripts/elice_server/start_demo.sh" | "${SSH[@]}" "cat > $REMOTE/start_demo.sh"
    cat "$ROOT/backend/scripts/elice_server/stop_demo.sh"  | "${SSH[@]}" "cat > $REMOTE/stop_demo.sh"
    exec bash "$0" start ;;
  stop)
    "${SSH[@]}" "bash $REMOTE/stop_demo.sh" ;;
  url)
    URL="$("${SSH[@]}" "cat $REMOTE/URL.txt 2>/dev/null")"
    [ -n "$URL" ] && show "$URL" || echo "켜져 있는 주소가 없습니다. bash backend/scripts/elice_demo.sh 로 켜세요." ;;
  log)
    "${SSH[@]}" "tail -n 60 $REMOTE/logs/server.log" ;;
  start|*)
    echo "[start] 엘리스에서 Qwen + 서버 + 임시 주소를 켭니다 (30초~1분)..."
    URL="$("${SSH[@]}" "bash $REMOTE/start_demo.sh" | tail -1)"
    case "$URL" in
      https://*) show "$URL"; echo "맥을 꺼도 됩니다. 끄려면: bash backend/scripts/elice_demo.sh stop" ;;
      *) echo "켜지 못했습니다: $URL"; exit 1 ;;
    esac ;;
esac
