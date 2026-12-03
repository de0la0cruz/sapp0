#!/bin/zsh
set -eu
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")"
exec "$HOME/Library/Application Support/Sapp0/podcast-runtime/venv/bin/python" -B produce.py "$@"
