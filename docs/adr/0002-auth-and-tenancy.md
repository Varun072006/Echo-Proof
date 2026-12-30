# ADR 0002 — Authentication, Sessions, CSRF, and Multi-Tenant Isolation

- **Status**: Accepted (Phase 0 Implementation)
- **Date**: 2026-12-30

## Decision

1. **Passwords**: Hash with Argon2id via `argon2-cffi`. Users are admin-created only; initial admin is bootstrapped via CLI (`python -m app.cli bootstrap-admin`) reading password from `BOOTSTRAP_ADMIN_PASSWORD` or interactive `getpass`. Never bundle default passwords.
2. **Sessions**: Generate opaque 256-bit random tokens (`secrets.token_urlsafe(32)`). Persist only the HMAC-SHA256 hash (`SESSION_PEPPER`) in PostgreSQL `sessions` table with `expires_at`, `revoked_at`, `user_id`, `workspace_id`, and `csrf_token_hash`. Rotate session on every login; revoke on logout or expiry.
3. **Cookies**: Deliver session token in `HttpOnly`, `SameSite=Lax` cookie. `Secure` flag is **true by default**; disabling `Secure` requires explicit `DEV_INSECURE_LOCALHOST_COOKIES=true` and is rejected at startup if `APP_ENV=production`.
4. **CSRF & Origin Defense**: Every cookie-authenticated mutating request (`POST`, `PUT`, `PATCH`, `DELETE`) requires:
   - `Origin` header (when present, or strict check against `ALLOWED_ORIGINS`) matching an allowed origin.
   - `X-CSRF-Token` header whose HMAC-SHA256 matches the active session's `csrf_token_hash` (constant-time compare).
   - Exception: `/api/v1/auth/login` uses `Origin` validation + login rate limiting (no prior session exists).
   - Exception: `/api/v1/webhooks/*` uses separate machine bearer authentication, never browser cookies.
5. **Login Rate Limiting**: Per-(IP, email) sliding-window counter failing with HTTP `429` (`retryable: true`). Phase 0 uses a thread-safe in-process limiter for single-API dev; Phase 5 evaluates DB-backed/proxy rate limits for multi-replica deployment.
6. **Multi-Tenancy**: Server derives `workspace_id` from the verified session membership (or verified integration record for webhooks). Request bodies never authorize workspace access. Every scoped table carries `workspace_id NOT NULL` and composite foreign keys `(workspace_id, <parent_id>)` referencing unique `(workspace_id, id)` keys on parent tables.
7. **PostgreSQL RLS Stance**: Phase 0 enforces tenant isolation at the application query layer + composite FKs, verified by two-workspace integration tests. PostgreSQL RLS is intentionally **not claimed** until/unless configured and tested with a non-owner DB role and transaction-local `SET LOCAL app.workspace_id`.

## Consequences
- Zero reliance on `localStorage` tokens or JWT revocation complexity.
- Composite FKs guarantee at the database level that cross-workspace child links cannot be inserted even by a buggy query.
- Clear honesty about in-process rate limiting and RLS status.
