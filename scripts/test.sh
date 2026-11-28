#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a
. ./.env
set +a
test_db="holdem_test_$(date +%s)_${RANDOM}"
cleanup() { docker compose exec -T db dropdb -U holdem --if-exists "$test_db" >/dev/null; }
trap cleanup EXIT
docker compose exec -T db createdb -U holdem "$test_db"
docker compose run --rm --no-deps -v "$PWD/backend:/srv/backend" \
  -e TEST_DATABASE=1 -e DATABASE_URL="postgresql+psycopg://holdem:${POSTGRES_PASSWORD}@db:5432/${test_db}" \
  app sh -c 'alembic upgrade head && pytest -q tests/test_bootstrap.py tests/test_game.py tests/test_room.py tests/test_api.py tests/test_operations.py'
docker run --rm -v "$PWD/frontend:/build" -w /build node:22.20.0-bookworm-slim sh -c 'npm ci --no-audit --no-fund && npm test && npm run build'
