#!/usr/bin/env bash
set -u
cd /Users/polinka/soa/lab3 && ./deploy.sh down >/dev/null 2>&1
cd /Users/polinka/soa/lab4
./deploy.sh down >/dev/null 2>&1
./deploy.sh > /tmp/lab4_deploy.txt 2>&1 || { echo DEPLOY FAILED; tail -20 /tmp/lab4_deploy.txt; }
./scripts/init_llm.sh 2>&1 | tail -3
docker compose build agent-cli >/dev/null 2>&1
python3 -I scripts/seed_agents.py
docker compose run --rm -T agent-cli python -m agents.fc_client "Find patient Ivanenko Oleh" 2>/dev/null | tail -3
docker compose ps --format 'table {{.Name}}\t{{.Status}}' | head -20
