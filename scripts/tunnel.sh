#!/usr/bin/env bash
# Publish the local backend on a public HTTPS URL via a Cloudflare quick tunnel.
#
#   bash scripts/tunnel.sh
#
# This is NOT a deployment. The URL lives only as long as this process and this
# machine, and the hostname changes on every restart. It is for demos, a
# portfolio link, or showing someone the project — not for real users.
#
# Free, no Cloudflare account, no card, no domain. WebSockets work, so the
# /ws/voice narration session behaves exactly as it does locally.
#
# KNOWN LIMIT — measured, not guessed: Cloudflare's edge cuts any single HTTP
# response off at ~100s with a 524. Verified on a quick tunnel: a 150s response
# returned 524 after 126s. /api/generate-lesson normally finishes well inside
# that (24-54s across detailed and max lessons), but a slow model day or the
# fallback chain engaging can cross it, and that request will fail. WebSocket
# connections are exempt from the limit entirely.
set -euo pipefail

PORT="${PORT:-8000}"
CF="${CF:-/c/Program Files (x86)/cloudflared/cloudflared}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY=.venv/Scripts/python.exe
[[ -x "$PY" ]] || PY=.venv/bin/python

if [[ ! -f frontend/dist/index.html ]]; then
  echo "frontend/dist is missing — the tunnel would serve the API with no UI."
  echo "Build it first:  cd frontend && npm run build"
  exit 1
fi

LOG_DIR="$(mktemp -d)"
cleanup() {
  echo
  echo "==> shutting down"
  [[ -n "${TUNNEL_PID:-}" ]] && kill "$TUNNEL_PID" 2>/dev/null || true
  [[ -n "${API_PID:-}"    ]] && kill "$API_PID"    2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "==> starting backend on 127.0.0.1:$PORT"
"$PY" -m uvicorn backend.main:app --host 127.0.0.1 --port "$PORT" \
  > "$LOG_DIR/api.log" 2>&1 &
API_PID=$!

until grep -q "Application startup complete" "$LOG_DIR/api.log" 2>/dev/null; do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "backend died on startup:"; tail -20 "$LOG_DIR/api.log"; exit 1
  fi
  sleep 1
done
echo "    backend up"

# api.trycloudflare.com can take longer than cloudflared's ~15s client timeout
# to hand out a hostname, and cloudflared exits when it does. Retry a few times.
# The grep excludes `api.` because the failure message itself names that host.
URL=""
for attempt in 1 2 3 4 5; do
  echo "==> opening Cloudflare quick tunnel (attempt $attempt)"
  "$CF" tunnel --url "http://localhost:$PORT" > "$LOG_DIR/tunnel.log" 2>&1 &
  TUNNEL_PID=$!

  # The hostname is only printed once the edge has registered the connection.
  for _ in $(seq 1 60); do
    URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG_DIR/tunnel.log" \
      | grep -v '^https://api\.' | head -1 || true)"
    [[ -n "$URL" ]] && break
    kill -0 "$TUNNEL_PID" 2>/dev/null || break
    sleep 2
  done
  [[ -n "$URL" ]] && break
  kill "$TUNNEL_PID" 2>/dev/null || true
done

if [[ -z "${URL:-}" ]]; then
  echo "tunnel failed to come up:"; tail -20 "$LOG_DIR/tunnel.log"; exit 1
fi

# DNS for a fresh quick tunnel can lag the hostname being printed, and may come
# up AAAA-only for a minute. A browser handles that; curl here may not.
echo
echo "    $URL"
echo
echo "    logs: $LOG_DIR"
echo "    Ctrl+C to stop. The URL dies with this process."
wait
