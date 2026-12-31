#!/usr/bin/env bash
set -euo pipefail

MODEL="${ECHO_LOCAL_MODEL:-mlx-community/Qwen3-4B-Instruct-2507-4bit}"
HOST="${ECHO_LOCAL_LLM_HOST:-127.0.0.1}"
PORT="${ECHO_LOCAL_LLM_PORT:-8080}"

exec mlx_lm.server \
  --model "$MODEL" \
  --host "$HOST" \
  --port "$PORT" \
  --temp 0 \
  --max-tokens 1600 \
  --prompt-cache-size 4
