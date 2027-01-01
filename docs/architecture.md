# ECHO-PROOF DIAGNOSIS — Architecture Contract

> **PID TG0921555** · TECHgium Prototype · Bannari Amman Institute of Technology  
> Status: **Phase 0 Proposed Architecture (Awaiting Approval)** — no application code or benchmark results exist yet.  
> Primary source: [ECHO-PROOF_Master_Build_Plan.md](file:///c:/Users/varun/Downloads/Echo-Proof/ECHO-PROOF_Master_Build_Plan.md) + build prompt specification.

---

## 1. Executive Summary & Positioning

ECHO-PROOF DIAGNOSIS is an evidence-grounded divergence/convergence incident-investigation engine that sits above existing monitoring platforms via authenticated webhooks and read-only queries.

- **LLM proposes, mathematics judges, RL investigates.**
- Not a generic chatbot, not a monitoring replacement, and not an autonomous production remediation tool.
- Every investigation produces one of four deterministic, reason-coded outcomes: `SELECT`, `SYNTHESIZE`, `TEST`, or `ABSTAIN`, backed by a monotonic, replayable audit trail.
- Execution modes are explicitly distinguished across UI, API, and artifacts: `LIVE`, `LAB`, `REPLAY` (with `DEGRADED` flagged when running deterministic candidate templates without an external LLM provider, and `UNCALIBRATED` flagged when no validated calibration artifact applies).

---

## 2. Logical Architecture

```mermaid
flowchart TB
  S["Sandbox Services / Authorized System"] --> P["Prometheus"]
  S --> O["OTel Collector"]
  O --> L["Loki"]
  O --> J["Jaeger"]
  P --> A["Alertmanager"]
  G["External Monitoring Provider"] --> W
  A --> W["Authenticated Webhook Adapter"]
  W --> D[("PostgreSQL: Inbox, Jobs, State, Audit")]
  D --> K["Investigation Worker (same backend image)"]
  K --> C["Read-Only Collector Adapters"]
  C --> P
  C --> L
  C --> J
  C --> R["Topology & Deploy Records"]
  C --> E["Normalize, Hash & Redact Evidence"]
  E --> H["Divergence: Hypothesis Generator & 4-Axis Distinctness"]
  E --> V["Evidence Labeling & Lineage DAG"]
  H --> V
  V --> B["Deterministic Belief Scorer & Calibration"]
  B --> T["Decision Gate & Atomic Budget Controller"]
  B --> M["Planner: Greedy EIG / 2-Step Lookahead / Frozen RL"]
  M --> T
  T --> X{"Gate Outcome"}
  X --> Q["SELECT / SYNTHESIZE / ABSTAIN"]
  X --> N["TEST (read-only allowlisted query)"]
  N --> Z["Allowlisted Test Executor"]
  Z --> E
  D --> U["FastAPI Query API + SSE"]
  T --> D
  U --> F["React Investigation Workbench (Evidence Desk)"]
  TR["Offline Simulator + Replay Manifests"] --> RL["Train / Calibrate / Benchmark"]
  RL --> M
```

### One-Way Dependency Rule
```
api / auth / db / jobs / adapters / services  --->  domain (pure Python)
```
Pure domain modules (`backend/app/domain/{divergence,evidence,lineage,belief,decision,planner}`) **never** import FastAPI, SQLAlchemy, httpx, UI code, LLM SDKs, or ground truth stores. All external I/O passes through dependency-injected port interfaces.

---

## 3. Runtime & Deployment Topology

```mermaid
flowchart LR
  Browser["Browser (Evidence Desk UI)"] -->|same-origin HTTP/HTTPS| Proxy["Caddy Reverse Proxy + Static UI"]
  Proxy --> API["FastAPI API"]
  AM["Alertmanager"] -->|integration bearer token, private net| API
  API --> PG[("PostgreSQL (Platform DB)")]
  WK["Worker Process (same backend image)"] --> PG
  WK --> OBS["Prometheus / Loki / Jaeger"]
  WK -->|redacted structured JSON, opt-in| LLM["Gemini or OpenAI-Compatible Adapter"]
  WK --> ART["Read-only Policy & Calibration Artifacts"]
  subgraph PrivateComposeNet["Private Docker Network"]
    API
    PG
    WK
    AM
    OBS
    LAB["Lab Profile: Gateway / Checkout v1,v2 / Payment / Lab PG / Loadgen"]
  end
  CTL["Lab Controller (isolated truth store)"] -.->|LAB_CONTROLLER only| LAB
```

- **Modular monolith + separate worker process**: single backend image, shared Pydantic schemas and SQL transactions. No Redis required for correctness — PostgreSQL provides the transactional inbox, `FOR UPDATE SKIP LOCKED` job queue, lease recovery, and monotonic event sequence.
- **Compose profiles**:
  - Default profile: `proxy`, `api`, `worker`, `postgres` (bound to loopback only in dev; no lab services or fault controls).
  - `lab` profile (`compose.lab.yaml`): sandbox services, load generator, isolated `lab-postgres`, `lab-controller` (separate credentials and ground-truth store), Prometheus, Alertmanager, OTel Collector, Loki, Jaeger. Optional Grafana.
- **Host port caution**: Native Windows `postgresql-x64-15` is running locally on host port 5432. Platform DB stays private inside Docker network (or maps to loopback `127.0.0.1:15432` if exposed for local tooling).

---

## 4. Core Data, Queue & Event Flow

```mermaid
sequenceDiagram
  participant M as Alertmanager
  participant A as FastAPI API
  participant D as PostgreSQL
  participant W as Worker
  participant O as Read-Only Telemetry
  participant U as Workbench UI
  M->>A: POST /api/v1/webhooks/alertmanager/{integration_id}
  A->>A: Bearer hash verify (const-time), size/rate limit, parse grouped payload
  A->>D: TX: insert alert_inbox + group incident + enqueue job
  D-->>A: COMMIT
  A-->>M: 202 Accepted
  W->>D: SELECT ... FOR UPDATE SKIP LOCKED (lease + version)
  W->>O: Bounded read-only queries (metrics, logs, traces, topology)
  W->>D: Persist evidence, lineage DAG, hypotheses, beliefs, audit events
  W->>D: Evaluate gate + planner recommendation -> commit decision_event
  D-->>U: SSE stream (monotonic sequence, Last-Event-ID + poll fallback)
  U->>A: POST /investigations/{id}/tests/{test_id}/execute (CSRF + Idempotency-Key)
  A->>D: TX: atomic budget reservation + enqueue test job
  W->>O: Execute allowlisted parameterized test query
  W->>D: Compare revision, append evidence, recompute full belief snapshot
```

Key operational invariants:
- `202 Accepted` only after the inbox + job transaction commits.
- Alert delivery dedup (`(workspace_id, integration_id, event_key)`) is separate from alert fingerprint and semantic observation identity (`origin_observation_id` / `canonical_hash`).
- Repeated delivery does not spawn a duplicate LLM investigation run.
- Resolved alerts update operational status; they **never** prove root cause.
- Lease expiry recovery with capped jittered retries and DLQ. Optimistic revision checks ensure stale worker results cannot overwrite newer decisions.

---

## 5. Core Reasoning Contract (Summary)

1. **Divergence**: At most 10 total proposals (across initial + at most 1 regeneration), at most 5 active substantive states (including any compound state) plus explicit `UNKNOWN`. Four-axis distinctness:
   $$D = 0.35\,d_{\text{cause}} + 0.15\,d_{\text{assume}} + 0.20\,d_{\text{evidence}} + 0.30\,d_{\text{predict}}$$
   Initial configurable threshold: `0.40`. Merge only genuine rewordings; preserve observationally equivalent distinct mechanisms and seek distinguishing tests.
2. **Lineage**: Acyclic `DERIVED_FROM` DAG plus undirected soft-dependence links. Canonical representative across all hypotheses (no cherry-picked max LR). Exact/derived echoes contribute zero new weight. Soft correlation factor `1 / (1 + rho * (n - 1))` applied once after exact collapse. Missing evidence gives no negative update.
3. **Belief Scoring**: Mutually exclusive single-only, explicit compound, and `UNKNOWN` states. Log prior + sum of group-weighted log likelihood factors, stabilized softmax. Deterministic sorted processing; identical result under arrival permutation. Heuristic initial factors `[4, 1.6, 1, 0.6, 0.25]` and `UNKNOWN` prior `0.1` clearly marked uncalibrated until held-out calibration artifact exists.
4. **Synthesis**: Score explicit compatible joint causal state with joint-specific causal predictions; **never** sum `P(H1) + P(H2)`.
5. **Gate & Budgets**:
   - `SELECT`: calibrated top >= `0.80`, margin >= `0.25`, coverage >= `0.60`, independent evidence, no critical contradiction, no unknown/OOD blocker, acceptable expected risk.
   - `SYNTHESIZE`: explicit supported joint state >= `0.85`.
   - `TEST`: feasible authorized action with positive net expected risk reduction (or justified preparatory long-horizon plan).
   - `ABSTAIN`: reason-coded refusal otherwise. Ties never `SELECT`.
   - Defaults: 5+`UNKNOWN`, <=10 proposals, <=1 regen, <=6 tests, <=12 LLM calls, 60s active step, 10 min wall-clock deadline, 10 cost units (`C_wrong = 10`, `C_abstain = 3.5`).

---

## 6. Security Architecture Summary

- **Auth & Sessions**: Argon2id password hashing; admin bootstrap via CLI/env secret (no bundled credentials); opaque random session tokens stored hashed in DB; `HttpOnly`, `SameSite=Lax` cookie (`Secure` in HTTPS deploy mode, explicit localhost-only dev exception); rotation on login; logout revocation; login rate limiting; synchronizer CSRF token + `Origin` verification on mutations.
- **RBAC**: `ADMIN`, `ANALYST`, `VIEWER`, `LAB_CONTROLLER`.
- **Machine Auth**: Integration-scoped hashed webhook bearer token, constant-time compare, rotation/revocation, body/rate caps, never in URLs.
- **Tenant Isolation**: Server-derived `workspace_id` from verified membership/integration; compound foreign keys `(workspace_id, <entity_id>)` across all scoped tables; SSE, export, and nested routes tested across two workspaces.
- **Secrets & Privacy**: Retrievable provider/integration credentials encrypted at app layer (Fernet/AES-GCM with versioned external key); verification tokens hashed; secret/PII redaction before external LLM; sensitive egress disabled by default.
- **SSRF & Injection Defense**: Fixed allowlisted query templates and typed args only; no LLM shell/HTTP/SQL/PromQL; allowlisted hosts/schemes/ports with IP resolution checks and redirect rejection; untrusted log/alert text never treated as instructions.
- **Ground Truth Isolation**: Separate DB/credentials/API scope for `lab-controller` and evaluator. No true fault label ever enters telemetry, worker state, prompts, UI investigator views, or RL policy observations.

---

## 7. Repository Layout

```text
echo-proof/
  AGENTS.md  README.md  .env.example  compose.yaml  compose.lab.yaml
  docs/{architecture.md,adr/,contracts/,security.md,runbook.md,demo.md,build-status.md}
  backend/{pyproject.toml,uv.lock,app/{main.py,config.py,api/,auth/,db/,jobs/,domain/,adapters/,services/},migrations/,tests/{unit,property,integration,security}}
  frontend/{package.json,package-lock.json,src/{app,api,components,features,styles},tests/}
  lab/{gateway,checkout,payment,loadgen,controller,observability}
  ml/{env.py,train.py,policy.py,calibrate.py,baselines.py,evaluate.py,tests/}
  datasets/{README.md,manifests/,fixtures/}
  artifacts/{README.md}
  scripts/{bootstrap,seed,smoke,reset,demo}
  e2e/
  .github/workflows/ci.yml
```
