# ECHO-PROOF DIAGNOSIS — Operations & Deployment Runbook

> **TECHgium PID TG0921555** · Verified on Windows 11 PowerShell 5.1 + Docker Desktop (`29.7.2`, Compose `v5.5.0`).

---

## 1. Clean Clone Bootstrap (Windows PowerShell)

```powershell
# 1. Generate local gitignored .env with random secrets (never commit .env)
.\scripts\bootstrap.ps1

# 2. If host port 8080 is occupied, edit PUBLIC_PROXY_PORT & ALLOWED_ORIGINS in .env
#    (local verified setup used 8088). Default Postgres host port is 127.0.0.1:15432
#    to avoid colliding with native Windows PostgreSQL on 5432.

# 3. Start default platform stack (postgres, api, worker, Caddy proxy)
docker compose up --build -d

# 4. Run database migrations & bootstrap initial ADMIN (reads password from .env)
docker compose exec -T api alembic upgrade head
$envMap = @{}; Get-Content .env | ForEach-Object { if ($_ -match '^([^#][^=]*)=(.*)$') { $envMap[$matches[1].Trim()] = $matches[2].Trim() } }
docker compose exec -T -e BOOTSTRAP_ADMIN_PASSWORD="$($envMap['BOOTSTRAP_ADMIN_PASSWORD'])" api `
  python -m app.cli bootstrap-admin --email "$($envMap['BOOTSTRAP_ADMIN_EMAIL'])" --workspace "$($envMap['BOOTSTRAP_WORKSPACE_NAME'])"

# 5. Open Evidence Desk UI (loopback only)
# http://127.0.0.1:8088   (or configured PUBLIC_PROXY_PORT)
```

*(Linux / WSL2: use `bash scripts/bootstrap.sh` instead of `.\scripts\bootstrap.ps1`.)*

---

## 2. Isolated Lab Profile (Start / Stop / Reset / TTL)

The `lab` profile is **opt-in only** and never enabled in production deployments.

```powershell
# Prepare workspace telemetry integrations + gitignored lab/secrets/*
.\scripts\setup-lab.ps1

# Start all 10 isolated lab/observability containers (capped memory)
docker compose -f compose.yaml -f compose.lab.yaml --profile lab up --build -d

# Stop lab profile to free RAM when idle (~0.97 GB host RAM observed with all 14 running)
docker compose -f compose.yaml -f compose.lab.yaml --profile lab stop

# Tear down lab containers completely (keeps platform stack intact)
docker compose -f compose.yaml -f compose.lab.yaml --profile lab down
```

### Launching & Resetting Sandbox Faults (`LAB_CONTROLLER` Only)

- Loopback-only endpoint: `http://127.0.0.1:18090` (requires `X-Lab-Controller-Token` header from `.env` `LAB_CONTROLLER_TOKEN`).
- Every fault automatically expires after `ttl_seconds` (default `120s`, max `600s`).
- Manual reset: `POST http://127.0.0.1:18090/runs/<run_id>/reset` with `X-Lab-Controller-Token`.
- Hidden truth reveal (controller only, never exposed to analyst UI): `GET http://127.0.0.1:18090/runs/<run_id>/truth`.
- Available fault profiles: `payment_outage`, `checkout_pool_exhaustion`, `checkout_latency_regression`, `gateway_overload` (omit `fault_type` for blind random selection).

---

## 3. Running Tests, Benchmarks & ML Training

> **Python trap on Windows**: bare `python` may point to Python `3.10.11`. Always use `uv run` inside `backend/` or `ml/` (pinned to Python `3.12`).

```powershell
# Dedicated test DB (never truncates live demo DB `echoproof`)
$envMap = @{}; Get-Content .env | ForEach-Object { if ($_ -match '^([^#][^=]*)=(.*)$') { $envMap[$matches[1].Trim()] = $matches[2].Trim() } }
docker compose exec -T postgres psql -U "$($envMap['POSTGRES_USER'])" -d postgres -c "CREATE DATABASE echoproof_test;"

# Backend lint, strict mypy, unit + integration + security
$env:TEST_DATABASE_URL = "postgresql+psycopg://$($envMap['POSTGRES_USER']):$($envMap['POSTGRES_PASSWORD'])@127.0.0.1:$($envMap['POSTGRES_HOST_PORT'])/echoproof_test"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
cd backend
uv run ruff check .
uv run mypy app tests
uv run pytest tests/unit tests/integration tests/security -v
$env:PYTHONPATH = "."
uv run python ../scripts/bench_phase5.py

# Frontend lint, typecheck, unit tests, production build
cd ..\frontend
npm ci
npm run lint
npm run typecheck
npm run test
npm run build

# ML unit tests, multi-seed Q-learning, calibration & held-out evaluation
cd ..\ml
uv run pytest -v
uv run python train.py
```

---

## 4. Backup, Restore & Secret Rotation

### PostgreSQL Backup & Restore
```powershell
# Logical backup (encrypt archive externally before off-host storage)
docker compose exec -T postgres pg_dump -U echoproof_app -Fc echoproof > echoproof_backup.dump

# Restore into target DB (destructive if --clean is used — verify target first!)
Get-Content -Encoding Byte echoproof_backup.dump | docker compose exec -T postgres pg_restore -U echoproof_app -d echoproof --no-owner
```
*(Honesty note: local Docker volumes are **not** encrypted at rest by default; use host/cloud encrypted volumes and encrypted backup storage in deployed environments.)*

### Fernet Key Rotation
1. Generate a new key: `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
2. Prepend to `ENCRYPTION_KEYS=v2:<new>,v1:<old>` and set `ENCRYPTION_ACTIVE_KEY_ID=v2`.
3. Restart `api` and `worker` (new credentials encrypt with `v2`; existing rows still decrypt with `v1`).
4. Re-encrypt existing `integrations.encrypted_credentials` rows under `v2`, then remove `v1`.

---

## 5. Private HTTPS Deployment Plan (Not Yet Deployed Publicly)

Before any non-localhost deployment (requires explicit authorization):
1. Set `APP_ENV=production`, `APP_DEBUG=false`, `DEV_INSECURE_LOCALHOST_COOKIES=false`.
   *(API fails closed at startup if insecure cookies or wildcard CORS are enabled in production.)*
2. Configure Caddy domain block in `caddy/Caddyfile` for automatic TLS termination (`HTTPS` + `HSTS`).
3. Do **not** include `compose.lab.yaml` or any fault-injection service in production Compose.
4. Keep `postgres`, `api`, `worker`, and `/metrics` on private internal networks; expose only Caddy `443`.
5. Use managed encrypted volumes, encrypted automated backups, externalized secrets, and dedicated read-only monitoring tokens.
6. Configure external LLM egress (`LLM_ALLOW_EXTERNAL_EGRESS=true`) **only** after explicit data-privacy approval.
