#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$#" -eq 1 ] || { echo '用法：bash scripts/restore.sh /absolute/path/backup.dump' >&2; exit 2; }
file="$(realpath -- "$1")"
[ -f "$file" ] && [ -s "$file" ] || { echo '备份文件不存在或为空' >&2; exit 2; }
# Validate before stopping a running service.
docker compose exec -T db pg_restore --list < "$file" >/dev/null
# Keep the explicit input safe even when backup retention removes the original.
tmp="$(mktemp)"
trap 'rm -f -- "$tmp"' EXIT
chmod 600 "$tmp"
cp -- "$file" "$tmp"
docker compose stop app
bash scripts/backup.sh
docker compose exec -T db pg_restore -U holdem -d holdem --clean --if-exists --single-transaction < "$tmp"
docker compose run --rm --no-deps app sh -c 'alembic upgrade head && python -m app.cli check-ledger'
docker compose up -d app
bash scripts/smoke_test.sh
