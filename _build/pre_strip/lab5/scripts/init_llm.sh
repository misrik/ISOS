#!/usr/bin/env bash
# ЛР4: завантаження локальної моделі в Ollama і створення варіанту з 4 потоками
# (Apple M4: 4 продуктивні ядра; потоки на енергоефективних ядрах сповільнюють інференс у VM)
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T ollama ollama pull qwen2.5:3b
printf 'FROM qwen2.5:3b\nPARAMETER num_thread 4\nPARAMETER num_ctx 4096\n' | \
  docker compose exec -T ollama sh -c 'cat > /tmp/Modelfile && ollama create qwen2.5-3b-t4 -f /tmp/Modelfile'
docker compose exec -T ollama ollama list
