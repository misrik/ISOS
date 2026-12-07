#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" == "down" ]]; then
  docker compose down -v --remove-orphans
  exit 0
fi

docker compose build
docker compose up -d --wait --remove-orphans \
  --scale patient-profile-service="${PROFILE:-1}" \
  --scale wear-tracking-service="${WEAR:-1}" \
  --scale discomfort-service="${DISCOMFORT:-1}" \
  --scale reminder-service="${REMINDER:-1}" \
  --scale notification-service="${NOTIFICATION:-1}" \
  --scale reporting-service="${REPORTING:-1}"

docker compose ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}'
echo
echo "API Gateway:     http://localhost:8080/api/..."
echo "Consul UI:       http://localhost:8500/ui"
echo "RabbitMQ UI:     http://localhost:15672"
echo
sleep 3
curl -s http://localhost:8080/registry | python3 -m json.tool
