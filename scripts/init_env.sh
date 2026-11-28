#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env ] || cp .env.example .env
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path('.env'); lines=p.read_text().splitlines()
values = {
    'POSTGRES_PASSWORD': secrets.token_hex(32),
    'SESSION_SECRET': secrets.token_hex(32),
    'BOOTSTRAP_ADMIN_USERNAME': 'admin_' + secrets.token_hex(4),
    'BOOTSTRAP_ADMIN_PASSWORD': secrets.token_urlsafe(32),
}
for key, value in values.items():
    matches=[i for i,line in enumerate(lines) if line.startswith(key+'=')]
    if not matches: lines.append(key+'='+value)
    elif not lines[matches[0]].split('=',1)[1].strip(): lines[matches[0]]=key+'='+value
p.write_text('\n'.join(lines)+'\n'); p.chmod(0o600)
PY
