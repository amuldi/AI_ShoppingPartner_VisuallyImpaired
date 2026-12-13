#!/bin/bash
# 앱 서버와 임시 주소를 끈다 (Ollama는 그대로 둔다).
D="$(cd "$(dirname "$0")" && pwd)"; Z="$(dirname "$D")"
pkill -f "$D/venv/bin/uvicorn" 2>/dev/null
pkill -f "$Z/bin/cloudflared" 2>/dev/null
rm -f "$D/URL.txt"
echo "꺼졌습니다. 임시 주소는 더 이상 열리지 않습니다."
