#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?Set DATABASE_URL in the environment}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_file="$BACKUP_DIR/booking-${timestamp}.dump"
pgpass_file="$(mktemp)"
trap 'rm -f "$pgpass_file"' EXIT
chmod 600 "$pgpass_file"

# SQLAlchemy's asyncpg URL scheme is converted here; credentials never go to stdout.
python3 - "$pgpass_file" <<'PY'
import sys
import os
from urllib.parse import unquote, urlsplit

url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
parsed = urlsplit(url)
host = parsed.hostname or "localhost"
port = str(parsed.port or 5432)
database = unquote(parsed.path.lstrip("/"))
user = unquote(parsed.username or "")
password = unquote(parsed.password or "")
escape = lambda value: value.replace("\\", "\\\\").replace(":", "\\:")
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    handle.write(":".join(escape(part) for part in (host, port, database, user, password)) + "\n")
PY

url_without_credentials="$(python3 - <<'PY'
import os
import sys
from urllib.parse import urlsplit, urlunsplit

url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
parsed = urlsplit(url)
host = parsed.hostname or "localhost"
netloc = f"{host}:{parsed.port or 5432}"
print(urlunsplit(("postgresql", netloc, parsed.path, parsed.query, "")))
PY
)"
PGPASSFILE="$pgpass_file" pg_dump --no-password --format=custom --file="$backup_file" "$url_without_credentials"
chmod 600 "$backup_file"

python3 - "$BACKUP_DIR" <<'PY'
from pathlib import Path
import sys

files = sorted(Path(sys.argv[1]).glob("booking-*.dump"), key=lambda path: path.stat().st_mtime, reverse=True)
for old in files[14:]:
    old.unlink()
PY

printf 'Database backup created: %s\n' "$backup_file"
