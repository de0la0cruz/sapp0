#!/bin/sh
set -eu
studio_models="$HOME/Library/Application Support/agng2 Studio/ollama/models"
export OLLAMA_HOST=127.0.0.1:11654
if test -d "$studio_models"; then export OLLAMA_MODELS="$studio_models"; fi
export OLLAMA_MAX_LOADED_MODELS=1
exec /usr/local/bin/ollama serve
