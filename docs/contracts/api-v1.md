# API v1 Contract

Base prefix: `/api/v1` (except internal probes `/health/live`, `/health/ready`, `/metrics`).  
Source of truth for TypeScript types: FastAPI OpenAPI schema exported to `frontend/src/api/openapi.json` -> generated `frontend/src/api/schema.d.ts`.

## Error Envelope

All non-2xx responses return JSON with **no stack traces**:

```json
{
  "code": "AUTH_FORBIDDEN",
  "message": "Insufficient role for this action.",
  "request_id": "c6f0b9d4-...",
  "retryable": false
}
```

Standard status codes: `400`, `401`, `403`, `404`, `409`, `422`, `429`, `503`.

## Phase 0 Implemented Endpoints

| Method | Path | Auth | Notes |
|---|---|---|---|
| `GET` | `/health/live` | Public (internal/proxy) | Liveness check (`status: "ok"`) |
| `GET` | `/health/ready` | Public (internal/proxy) | Checks PostgreSQL connectivity (`503` if down) |
| `POST` | `/api/v1/auth/login` | Public + Origin + Rate limit | Sets HttpOnly session cookie, returns user, workspace, role, `csrf_token` |
| `POST` | `/api/v1/auth/logout` | Session + CSRF + Origin | Revokes session in DB, clears cookie |
| `GET` | `/api/v1/auth/me` | Session | Returns active user, role, active workspace, `csrf_token` |
| `GET` | `/api/v1/workspaces` | Session | Returns workspaces where user holds verified membership |
| `GET` | `/api/v1/integrations` | Session | Scoped to active workspace; secrets **masked** (never returned) |
| `POST` | `/api/v1/integrations` | Session + CSRF + `ADMIN` | Creates integration, encrypts optional credential (Fernet), generates one-time webhook bearer token returned **once** at creation |
| `GET` | `/api/v1/integrations/{integration_id}` | Session | Scoped to active workspace (`404` for cross-workspace ID) |

## Planned Endpoints (Phases 1–4 — Not Yet Implemented)

- `POST /api/v1/integrations/{id}/verify` (Phase 1)
- `POST /api/v1/webhooks/alertmanager/{integration_id}` (Phase 1 — machine bearer token, `202 Accepted` after commit)
- `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `POST /api/v1/incidents/{id}/investigations` (Phase 1/2)
- `GET /api/v1/investigations/{id}/{hypotheses,evidence,lineage,beliefs,decision}` (Phase 2)
- `GET /api/v1/investigations/{id}/events` (SSE with `Last-Event-ID` + polling fallback, Phase 1/2)
- `POST /api/v1/investigations/{id}/{evidence,replay}` (Phase 2)
- `GET /api/v1/investigations/{id}/tests/recommendations`, `POST /api/v1/investigations/{id}/tests/{test_id}/execute` (Phase 2)
- `GET/POST /api/v1/evaluation/runs` (Phase 3)
- `POST /api/v1/lab/runs`, `POST /api/v1/lab/runs/{id}/reset` (Phase 1 — `LAB_CONTROLLER` only)
- `GET /metrics` (Phase 1/5 — internal only)

## Cursor Pagination Convention

List endpoints returning collections use `?limit=<1..100>&cursor=<opaque>` returning:
```json
{
  "items": [],
  "next_cursor": null
}
```
