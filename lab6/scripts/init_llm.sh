#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T ollama ollama pull qwen2.5:3b
printf 'FROM qwen2.5:3b\nPARAMETER num_thread 2\nPARAMETER num_ctx 4096\n' | \
  docker compose exec -T ollama sh -c 'cat > /tmp/Modelfile && ollama create qwen2.5-3b-t2 -f /tmp/Modelfile'
docker compose exec -T ollama ollama list
