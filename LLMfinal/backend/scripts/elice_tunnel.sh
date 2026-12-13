#!/bin/bash
# 맥 127.0.0.1:11435 → 엘리스 GPU 인스턴스(~/workdir Ollama) 127.0.0.1:11434 SSH 터널.
# 사용: bash scripts/elice_tunnel.sh        (끊기면 자동 재연결, Ctrl+C로 종료)
# 엘리스 쪽 Ollama가 꺼져 있으면 먼저 켠다:  ssh ... '~/workdir/start_ollama.sh'
KEY="${ELICE_KEY:-$HOME/.ssh/elice_key}"
HOST="${ELICE_HOST:?ELICE_HOST(엘리스 SSH 터널 호스트)를 환경변수로 지정하세요}"
PORT="${ELICE_PORT:?ELICE_PORT(엘리스 SSH 터널 포트)를 환경변수로 지정하세요}"
SSH=(ssh -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o ServerAliveInterval=20 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -p "$PORT" "elicer@$HOST")

"${SSH[@]}" 'curl -sf localhost:11434/api/version >/dev/null || ~/workdir/start_ollama.sh'
while true; do
  echo "[tunnel] 127.0.0.1:11435 → $HOST:$PORT (Ollama 11434)"
  "${SSH[@]}" -N -L 11435:127.0.0.1:11434
  echo "[tunnel] 끊김, 3초 뒤 재연결"; sleep 3
done
