#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_ROOT/.env"
EXAMPLE_FILE="$REPO_ROOT/.env.example"

if [[ -f "$ENV_FILE" && "${1:-}" != "--force" ]]; then
  echo ".env already exists at $ENV_FILE. Pass --force to regenerate (destructive)." >&2
  exit 1
fi

PY_BIN="python3"
if ! command -v "$PY_BIN" >/dev/null 2>&1; then
  echo "python3 is required to generate cryptographic secrets." >&2
  exit 1
fi

read -r DB_PASS SESSION_PEPPER CSRF_SECRET FERNET_KEY ADMIN_PASS < <(
  "$PY_BIN" -c "
import base64, secrets
print(
    secrets.token_hex(24),
    secrets.token_hex(32),
    secrets.token_hex(32),
    base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    secrets.token_hex(16),
)
"
)

awk \
  -v db="$DB_PASS" \
  -v sp="$SESSION_PEPPER" \
  -v cs="$CSRF_SECRET" \
  -v fk="$FERNET_KEY" \
  -v ap="$ADMIN_PASS" '
  /^POSTGRES_PASSWORD=/ { print "POSTGRES_PASSWORD=" db; next }
  /^DATABASE_URL=/ { gsub(/CHANGE_ME_STRONG_DB_PASSWORD/, db); print; next }
  /^SESSION_PEPPER=/ { print "SESSION_PEPPER=" sp; next }
  /^CSRF_SECRET=/ { print "CSRF_SECRET=" cs; next }
  /^ENCRYPTION_KEYS=/ { print "ENCRYPTION_KEYS=v1:" fk; next }
  /^BOOTSTRAP_ADMIN_PASSWORD=/ { print "BOOTSTRAP_ADMIN_PASSWORD=" ap; next }
  { print }
' "$EXAMPLE_FILE" > "$ENV_FILE"

chmod 600 "$ENV_FILE"
echo "Generated local .env with random secrets at $ENV_FILE (gitignored)."
echo "Initial admin password stored in BOOTSTRAP_ADMIN_PASSWORD inside .env (never commit .env)."
