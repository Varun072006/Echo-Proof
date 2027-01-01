import type { components } from './schema';

export type AuthUserResponse = components['schemas']['AuthUserResponse'];
export type IntegrationResponse = components['schemas']['IntegrationResponse'];
export type IntegrationCreateRequest = components['schemas']['IntegrationCreateRequest'];
export type IntegrationCreateResponse = components['schemas']['IntegrationCreateResponse'];
export type PaginatedIntegrations = components['schemas']['PaginatedIntegrations'];
export type IncidentSummary = components['schemas']['IncidentSummaryDTO'];
export type PaginatedIncidents = components['schemas']['PaginatedIncidentsDTO'];
export type EvidenceDTO = components['schemas']['EvidenceDTO'];
export type DecisionEventDTO = components['schemas']['DecisionEventDTO'];
export type ErrorEnvelope = components['schemas']['ErrorEnvelope'];

export interface HypothesisItem {
  id: string;
  causal_class: string;
  component: string;
  mechanism: string;
  status: string;
  is_unknown: boolean;
  distinctness_score: number | null;
  rejection_reason: string | null;
  record?: {
    assumptions?: string[];
    required_evidence?: string[];
    predictions?: Array<{
      signal: string;
      scope: string;
      direction: string;
      comparator: string;
      window_seconds: number;
    }>;
    falsifiers?: string[];
    related_test_ids?: string[];
  };
  claim_counts: {
    support: number;
    contradict: number;
    neutral: number;
    missing: number;
  };
}

export interface HypothesesResponse {
  revision: number;
  items: HypothesisItem[];
}

export interface LineageNode {
  id: string;
  provider: string;
  signal_type: string;
  service_id: string | null;
  canonical_hash: string;
  origin_observation_id: string | null;
  is_missing: boolean;
}

export interface LineageEdge {
  source: string;
  target: string;
  edge_type: string;
  rationale: string;
}

export interface LineageResponse {
  nodes: LineageNode[];
  edges: LineageEdge[];
}

export interface BeliefSnapshotItem {
  sequence: number;
  calibration_status: string;
  calibration_version: string | null;
  scorer_version: string;
  created_at: string;
  data: {
    probabilities: Record<string, number>;
    raw_probabilities: Record<string, number>;
    entropy: number;
    independent_groups: number;
    exact_echoes_collapsed: number;
    soft_rho: number;
  };
}

export interface DecisionResponse {
  status: string;
  sequence?: number;
  outcome?: string;
  payload?: {
    reason_codes?: string[];
    selected_hypothesis_ids?: string[];
    recommended_test_id?: string | null;
    top_probability?: number;
    margin?: number;
    evidence_coverage?: number;
    calibration_status?: string;
    generation_mode?: string;
    fallback_reason?: string | null;
    policy_version?: string;
    scorer_version?: string;
    revision?: number;
  };
  budget: Record<string, number>;
  created_at?: string;
}

export interface TestSpec {
  test_id: string;
  action_type: string;
  applicable_components: string[];
  read_only: boolean;
  cost_units: number;
  timeout_seconds: number;
  required_role: string;
}

export interface TestRecommendationsResponse {
  budget: Record<string, number>;
  tests: TestSpec[];
}

export interface ReplayResponse {
  run_id: string;
  revision: number;
  excluded_evidence_count: number;
  independent_groups: number;
  calibration_status: string;
  probabilities: Record<string, number>;
  entropy: number;
  mutated: boolean;
}

export interface EvaluationBaselineMetrics {
  name: string;
  utility: { mean: number; low_95: number; high_95: number };
  mean_cost: number;
  mean_tests: number;
  selective_coverage: number;
  selective_accuracy: number;
  unknown_abstention_rate: number;
}

export interface EvaluationReport {
  schema_version: string;
  execution_mode: string;
  manifest_sha256: string;
  policy_sha256: string;
  calibration_sha256: string;
  recommended_default_planner: string;
  honest_conclusion: string;
  toy_validation: {
    description: string;
    greedy_eig_direct: { mean_cost: number; accuracy: number; episodes: number };
    trained_q_learning: { mean_cost: number; accuracy: number; episodes: number };
  };
  b3_echo_ablation: {
    single_observation_p_h1: number;
    b3_naive_five_echo_p_h1: number;
    lineage_five_echo_p_h1: number;
    b3_echo_drift: number;
    lineage_echo_drift: number;
  };
  baselines_held_out: Record<string, EvaluationBaselineMetrics>;
  calibration: {
    temperature: number;
    n_samples: number;
    raw: { nll: number; brier: number; ece_equal_count_10: number };
    calibrated: { nll: number; brier: number; ece_equal_count_10: number };
  };
  generated_at: string;
}

export interface EvaluationRunsResponse {
  status: 'available' | 'not_run';
  runs: Array<{
    id: string;
    execution_mode: string;
    manifest_sha256: string;
    recommended_default_planner: string;
    generated_at: string;
    report: EvaluationReport;
  }>;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string;
  readonly retryable: boolean;

  constructor(status: number, envelope: ErrorEnvelope) {
    super(envelope.message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = envelope.code;
    this.requestId = envelope.request_id;
    this.retryable = envelope.retryable;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit & { csrfToken?: string | null; idempotencyKey?: string } = {},
): Promise<T> {
  const { csrfToken, idempotencyKey, headers: rawHeaders, ...rest } = options;
  const headers = new Headers(rawHeaders);
  if (rest.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (csrfToken) {
    headers.set('X-CSRF-Token', csrfToken);
  }
  if (idempotencyKey) {
    headers.set('Idempotency-Key', idempotencyKey);
  }

  const res = await fetch(path, {
    ...rest,
    headers,
    credentials: 'same-origin',
  });

  if (!res.ok) {
    let envelope: ErrorEnvelope = {
      code: 'HTTP_ERROR',
      message: `Request failed with status ${res.status}.`,
      request_id: res.headers.get('X-Request-ID') ?? 'unknown',
      retryable: res.status === 429 || res.status === 503,
    };
    try {
      const parsed = (await res.json()) as Partial<ErrorEnvelope>;
      if (parsed.code && parsed.message) {
        envelope = {
          code: parsed.code,
          message: parsed.message,
          request_id: parsed.request_id ?? envelope.request_id,
          retryable: Boolean(parsed.retryable),
        };
      }
    } catch {
      // keep safe fallback
    }
    throw new ApiClientError(res.status, envelope);
  }

  return (await res.json()) as T;
}

export const api = {
  getMe: () => requestJson<AuthUserResponse>('/api/v1/auth/me'),
  login: (email: string, password: string) =>
    requestJson<AuthUserResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  logout: (csrfToken: string) =>
    requestJson<{ status: string }>('/api/v1/auth/logout', {
      method: 'POST',
      csrfToken,
    }),

  listIntegrations: () => requestJson<PaginatedIntegrations>('/api/v1/integrations?limit=50'),
  createIntegration: (payload: IntegrationCreateRequest, csrfToken: string) =>
    requestJson<IntegrationCreateResponse>('/api/v1/integrations', {
      method: 'POST',
      body: JSON.stringify(payload),
      csrfToken,
    }),
  verifyIntegration: (integrationId: string, csrfToken: string) =>
    requestJson<IntegrationResponse>(`/api/v1/integrations/${integrationId}/verify`, {
      method: 'POST',
      csrfToken,
    }),

  listIncidents: (statusFilter?: string) =>
    requestJson<PaginatedIncidents>(
      `/api/v1/incidents?limit=50${statusFilter ? `&status=${encodeURIComponent(statusFilter)}` : ''}`,
    ),
  getEvidence: (runId: string) =>
    requestJson<EvidenceDTO[]>(`/api/v1/investigations/${runId}/evidence`),
  getHypotheses: (runId: string) =>
    requestJson<HypothesesResponse>(`/api/v1/investigations/${runId}/hypotheses`),
  getLineage: (runId: string) =>
    requestJson<LineageResponse>(`/api/v1/investigations/${runId}/lineage`),
  getBeliefs: (runId: string) =>
    requestJson<BeliefSnapshotItem[]>(`/api/v1/investigations/${runId}/beliefs`),
  getDecision: (runId: string) =>
    requestJson<DecisionResponse>(`/api/v1/investigations/${runId}/decision`),
  getTestRecommendations: (runId: string) =>
    requestJson<TestRecommendationsResponse>(`/api/v1/investigations/${runId}/tests/recommendations`),
  pollEvents: (runId: string, afterSeq = 0) =>
    requestJson<DecisionEventDTO[]>(
      `/api/v1/investigations/${runId}/events/poll?after_sequence=${afterSeq}`,
    ),
  triggerReasoning: (runId: string, csrfToken: string) =>
    requestJson<Record<string, unknown>>(`/api/v1/investigations/${runId}/reason`, {
      method: 'POST',
      csrfToken,
    }),
  executeTest: (
    runId: string,
    testId: string,
    service: string,
    csrfToken: string,
    idempotencyKey: string,
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/investigations/${runId}/tests/${encodeURIComponent(testId)}/execute`,
      {
        method: 'POST',
        body: JSON.stringify({ service }),
        csrfToken,
        idempotencyKey,
      },
    ),
  replayWhatIf: (runId: string, excludeEvidenceIds: string[], csrfToken: string) =>
    requestJson<ReplayResponse>(`/api/v1/investigations/${runId}/replay`, {
      method: 'POST',
      body: JSON.stringify({ exclude_evidence_ids: excludeEvidenceIds, soft_rho: 0 }),
      csrfToken,
    }),
  listEvaluationRuns: () => requestJson<EvaluationRunsResponse>('/api/v1/evaluation/runs'),
};
