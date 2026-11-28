#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p backups
file="backups/holdem_$(date -u +%Y%m%dT%H%M%S)_${RANDOM}.dump"
docker compose exec -T db pg_dump -U holdem -d holdem -Fc > "$file.tmp"
[ -s "$file.tmp" ]
mv "$file.tmp" "$file"
python3 - <<'PY'
import re
from pathlib import Path
files=[p for p in Path('backups').iterdir() if p.is_file() and re.fullmatch(r'holdem_\d{8}T\d{6}_\d+\.dump',p.name)]
for p in sorted(files,key=lambda p:p.stat().st_mtime,reverse=True)[7:]:p.unlink()
PY
printf '备份完成：%s\n' "$file"
