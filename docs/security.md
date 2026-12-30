# Threat Model & Security Design — ECHO-PROOF DIAGNOSIS

> Status: **Phase 0 Baseline** (controls implemented and tested progressively per phase gate; unimplemented controls are explicitly noted).

## 1. Threat Matrix

| Threat | Mitigation | Phase |
|---|---|---|
| **Forged alert webhook** | Separate machine auth: integration-scoped hashed bearer token (`SHA-256` with pepper), constant-time comparison (`hmac.compare_digest`), body size limit, rate limit, no secrets in URLs | P1 (schema in P0) |
| **Webhook / event replay** | Unique `(workspace_id, integration_id, event_key)` transactional inbox + separate alert fingerprint; exact repeat never starts a duplicate investigation | P1 (constraint in P0) |
| **Cross-workspace IDOR** | Server-derived `workspace_id` from verified membership/integration only; never trust request body/query `workspace_id`; compound FKs `(workspace_id, <entity_id>)`; tested across two workspaces including SSE & exports | P0 (SSE/export in P1/P4) |
| **Account takeover / session hijack** | Argon2id password hashing; admin-created users via CLI/env only; opaque random session tokens stored hashed in DB; rotation on login; expiry & logout revocation; `HttpOnly`, `SameSite=Lax`, `Secure` cookie (`DEV_INSECURE_LOCALHOST_COOKIES=true` strictly localhost dev); login rate limiter | P0 |
| **CSRF on cookie mutations** | Synchronizer CSRF token (`X-CSRF-Token` header verified against session-bound hashed token in DB) + strict `Origin` header validation on all state-changing routes | P0 |
| **Privilege escalation** | Explicit RBAC roles (`ADMIN`, `ANALYST`, `VIEWER`, `LAB_CONTROLLER`); fail-closed server dependency checks; `VIEWER` strictly read-only | P0 |
| **Secret leakage** | Versioned app-layer Fernet encryption for retrievable integration credentials; one-way hashed verification keys; write-only secret fields returning masked metadata only; `.env` gitignored; no secrets in logs, errors, URLs, prompts, or client storage | P0 |
| **Error / traceback leakage** | Centralized exception handlers returning stable envelope `{code, message, request_id, retryable}`; never expose stack traces or raw SQL errors | P0 |
| **SSRF via monitoring URLs / LLM** | Admin-configured allowlisted hosts, schemes (`http`/`https` internal allowlist, `https` prod), and ports; DNS IP resolution check against permitted ranges; reject HTTP redirects to unapproved targets; outbound timeouts and response size caps | P0 config / P1 adapter |
| **Prompt injection from untrusted logs/alerts** | Evidence text treated strictly as untrusted data, never instructions; strict JSON schema validation (`extra="forbid"`); cited evidence ID verification; secret/PII redaction before any external LLM call; external egress disabled by default | P2 |
| **Arbitrary query / shell execution** | Zero LLM-generated shell, SQL, PromQL, or HTTP URLs. Diagnostic tests use fixed allowlisted action IDs and typed Pydantic arguments only | P2 |
| **Unauthorized fault injection** | Fault controls exist solely in isolated `compose.lab.yaml` profile behind `LAB_CONTROLLER` credentials; TTL auto-expiry and reset; never exposed in production profile | P1 |
| **Ground-truth / eval leakage** | Separate DB and credentials for `lab-controller` and evaluator; zero true fault labels in telemetry, worker state, prompts, UI investigator views, or RL observation vectors; group-split manifests frozen before augmentation | P1 / P3 |

## 2. Encryption & Storage Honesty

- **Application layer**: Retrievable integration credentials are encrypted with versioned **Fernet** (`cryptography.fernet.Fernet`, AES-128-CBC + HMAC-SHA256). Each ciphertext is prefixed with its active key ID (e.g., `v1:...`) to support zero-downtime key rotation by prepending a new key to `ENCRYPTION_KEYS` and keeping older keys for decryption.
- **Verification-only tokens** (session tokens, CSRF tokens, webhook bearer tokens) are stored strictly as SHA-256 hashes with server pepper (`hmac.new`) and compared in constant time.
- **Passwords** use **Argon2id** (`argon2-cffi` defaults: memory-hard PHC format).
- **At-rest & transport honesty**:
  - In deployed HTTPS mode, Caddy terminates TLS (`Secure` cookie enforced when `DEV_INSECURE_LOCALHOST_COOKIES=false`).
  - Localhost dev HTTP mode is an explicit opt-in (`DEV_INSECURE_LOCALHOST_COOKIES=true`) and MUST be `false` in production (`app/config.py` fails closed if `APP_ENV=production` and `DEV_INSECURE_LOCALHOST_COOKIES=true`).
  - Database volume encryption and encrypted backups are deployment infrastructure responsibilities; local dev Docker volumes are **not** encrypted by default.

## 3. Data Retention, Export & Deletion

- Workspaces scope all persisted records. Deleting or offboarding a workspace cascades scoped records via foreign keys (documented in runbook).
- Redacted snapshots and query hashes are persisted instead of unbounded raw telemetry dumps.
- External LLM egress is **disabled by default** (`LLM_ALLOW_EXTERNAL_EGRESS=false`). Enabling it requires explicit operator consent and secret/PII redaction.

## 4. Key Rotation Procedure

1. Generate a new Fernet key (`v2`) and prepend to `ENCRYPTION_KEYS=v2:<new>,v1:<old>` with `ENCRYPTION_ACTIVE_KEY_ID=v2`.
2. Restart `api` and `worker` (new writes use `v2`; existing records continue decrypting with `v1`).
3. Re-encrypt stored `integrations.encrypted_credentials` rows under `v2` via audited maintenance CLI (planned for Phase 5).
4. Remove `v1` once zero rows reference it.
