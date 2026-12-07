#!/usr/bin/env bash
# Автоматизоване розгортання всіх контейнерів системи.
#   ./deploy.sh                    – по одному інстансу кожного сервісу
#   WEAR=3 PROFILE=2 ./deploy.sh   – горизонтальне масштабування окремих сервісів
#   ./deploy.sh down               – зупинити все і видалити дані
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
sleep 3   # дати Consul виконати перший health check
curl -s http://localhost:8080/registry | python3 -m json.tool
