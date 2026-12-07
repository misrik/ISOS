# СОА – лабораторні роботи 2–6 (Козлова П.П., КН-61мн)

Система обліку носіння протеза. Кожна лабораторна – окремий каталог, що доповнює попередню.
Одночасно запускайте лише один стенд (однакові порти); зупинка: `./deploy.sh down` у його каталозі.

| ЛР | Каталог | Запуск | Перевірка |
|----|---------|--------|-----------|
| 2 | `lab2/` | `./deploy.sh` | `python3 scripts/demo.py`, `python3 scripts/lb_test.py` |
| 3 | `lab3/` | `./deploy.sh` | `python3 scripts/saga_demo.py success\|dlq\|timeout\|outbox\|inbox` |
| 4 | `lab4/` | `./deploy.sh && ./scripts/init_llm.sh && python3 scripts/seed_agents.py` | `docker compose run --rm agent-cli python -m agents.fc_client "…"`, `… agents.mcp_client_test`, `… agents.a2a_demo` |
| 5 | `lab5/` | `./deploy.sh` | вхід: http://localhost:8080/auth/login?client=clinician-portal (dr.petrenko / Clinician#2026), `python3 scripts/auth_demo.py <token_лікаря> <token_пацієнта>` |
| 6 | `lab6/` | `WEAR=3 PROFILE=2 ./deploy.sh` | `python3 scripts/load.py --seconds 120 --rps 10`, `python3 scripts/chaos.py wear-tracking-service 2 --delay 900` |

Адреси (ЛР6): Grafana http://localhost:3000 · Prometheus http://localhost:9090 · Alertmanager http://localhost:9093 ·
Jaeger http://localhost:16686 · n8n http://localhost:5678 · тікети http://localhost:8099 · Keycloak http://localhost:8180

Усі паролі й токени в `.env` та `infra/keycloak` – тестові значення локального стенда.
ЛР4 використовує локальну модель Qwen2.5-3B в Ollama (CPU); для іншого провайдера змініть `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`.
MCP Inspector: `npx @modelcontextprotocol/inspector` → Streamable HTTP, `http://localhost:8090/mcp`, заголовок `Authorization: Bearer lab4-mcp-test-token`.
