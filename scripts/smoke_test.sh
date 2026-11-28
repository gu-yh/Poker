#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for i in {1..40}; do
  if curl --silent --fail http://127.0.0.1:8000/health/ready; then break; fi
  sleep 1
done
curl --fail --silent http://127.0.0.1:8000/health/ready
curl --fail --silent http://127.0.0.1:8000/ >/dev/null
[ "$(curl --silent -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/nonexistent)" = 404 ]
echo ' HTTP 健康检查通过；WebSocket及多人流程请运行 tests/e2e。'
