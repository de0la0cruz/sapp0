#!/bin/bash
# Double-click to start AG:NG Play - Catch the Sky, then open it in the browser.
cd "$(dirname "$0")" || exit 1
export CTS_PORT="${CTS_PORT:-48357}"
PORT="$CTS_PORT"
# sapp0-elevenlabs-host-hook-v1
if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/api/identity" 2>/dev/null | /usr/bin/python3 -c 'import sys,json; sys.exit(json.load(sys.stdin).get("app") != "catch-the-sky")' 2>/dev/null; then open "http://127.0.0.1:$PORT"; exit 0; fi
VENV="$HOME/.agng_play_catch_the_sky_venv"   # kept outside iCloud so it never syncs
if [ ! -x "$VENV/bin/python" ]; then
  echo "First run: building $VENV with Pillow..."
  /usr/bin/python3 -m venv "$VENV" && "$VENV/bin/pip" -q install --upgrade pip && "$VENV/bin/pip" -q install pillow || { echo "venv/Pillow install failed"; read -r; exit 1; }
fi
for t in ffmpeg ffprobe; do command -v $t >/dev/null || export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"; done
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
( sleep 1.5; open "http://127.0.0.1:$PORT" ) &
exec "$VENV/bin/python" server.py
