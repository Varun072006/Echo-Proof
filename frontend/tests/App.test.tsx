import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App } from '../src/app/App';

function renderApp() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

const adminUser = {
  user_id: 'u-1',
  email: 'admin@test.local',
  display_name: 'Admin User',
  workspace_id: 'ws-1',
  workspace_name: 'Alpha Ops',
  role: 'ADMIN',
  csrf_token: 'csrf-123',
  available_workspaces: [],
};

const sampleIncident = {
  id: 'inc-1',
  title: 'Payment 5xx Spike',
  severity: 'critical',
  status: 'OPEN',
  primary_service: 'payment',
  alert_deliveries: 5,
  unique_evidence_count: 2,
  latest_run_id: 'run-1',
  opened_at: '2026-12-30T10:00:00Z',
  updated_at: '2026-12-30T10:05:00Z',
};

const sampleIncident2 = {
  id: 'inc-2',
  title: 'Gateway Latency Rise',
  severity: 'warning',
  status: 'OPEN',
  primary_service: 'gateway',
  alert_deliveries: 1,
  unique_evidence_count: 1,
  latest_run_id: 'run-2',
  opened_at: '2026-12-30T10:00:00Z',
  updated_at: '2026-12-30T10:02:00Z',
};

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Evidence Desk UI Integration Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders login view when /api/v1/auth/me returns 401', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonRes(
        {
          code: 'AUTH_REQUIRED',
          message: 'Authentication required.',
          request_id: 'req-1',
          retryable: false,
        },
        401,
      ),
    );

    renderApp();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /^ECHO-PROOF$/i })).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Sign in/i })).toBeInTheDocument();
    expect(screen.getByText(/created by your workspace administrator/i)).toBeInTheDocument();
  });

  it('disables integration creation for VIEWER role', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/me')) {
        return jsonRes({ ...adminUser, email: 'viewer@test.local', display_name: 'Viewer', role: 'VIEWER' });
      }
      return jsonRes({ items: [], next_cursor: null });
    });

    renderApp();
    await waitFor(() => {
      expect(screen.getByText(/Read-only Viewer/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Create integration/i })).toBeDisabled();
    });
    expect(screen.getByText(/Read-only access/i)).toBeInTheDocument();
  });

  it('shows honest not_run state in Evaluation tab when no artifact exists', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/me')) return jsonRes(adminUser);
      if (url.includes('/api/v1/evaluation/runs')) return jsonRes({ status: 'not_run', runs: [] });
      return jsonRes({ items: [], next_cursor: null });
    });

    renderApp();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Benchmarks' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Benchmarks' }));
    await waitFor(() => {
      expect(screen.getByText(/No computed evaluation artifact found/i)).toBeInTheDocument();
    });
  });

  it('filters incidents by search, switches Guided/Expert, checks lineage & test failure honesty', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/me')) return jsonRes(adminUser);
      if (url.includes('/api/v1/incidents')) {
        return jsonRes({ items: [sampleIncident, sampleIncident2], next_cursor: null });
      }
      if (url.includes('/api/v1/integrations')) return jsonRes({ items: [], next_cursor: null });
      if (url.includes('/hypotheses')) {
        return jsonRes({
          revision: 1,
          items: [
            {
              id: 'h-1',
              causal_class: 'DEPENDENCY',
              component: 'payment',
              mechanism: 'Downstream payment returning 5xx',
              status: 'ACTIVE',
              is_unknown: false,
              distinctness_score: 0.72,
              rejection_reason: null,
              record: {
                assumptions: ['Upstream retries enabled'],
                predictions: [
                  {
                    signal: 'metric:error_rate_5m',
                    scope: 'payment',
                    direction: 'up',
                    comparator: '>',
                    window_seconds: 300,
                  },
                ],
                falsifiers: ['payment_traces_all_200'],
                required_evidence: ['trace'],
                related_test_ids: ['check_recent_traces'],
              },
              claim_counts: { support: 2, contradict: 0, neutral: 0, missing: 0 },
            },
            {
              id: 'h-rej',
              causal_class: 'RESOURCE',
              component: 'checkout',
              mechanism: 'Rejected duplicate mechanism',
              status: 'REJECTED',
              is_unknown: false,
              distinctness_score: 0.12,
              rejection_reason: 'Merged as rewording',
              claim_counts: { support: 0, contradict: 0, neutral: 0, missing: 0 },
            },
          ],
        });
      }
      if (url.includes('/evidence')) {
        return jsonRes([
          {
            id: 'e-1',
            provider: 'prometheus',
            source_id: 'prom-1',
            origin_observation_id: null,
            canonical_hash: 'abc123',
            signal_type: 'metric:error_rate_5m',
            service_id: 'payment',
            measurement_value: 0.45,
            unit: 'ratio',
            redacted_snippet: null,
            query_ref: 'error_rate_5m',
            provenance_reason: 'Direct scrape',
            is_missing: false,
            is_stale: false,
          },
          {
            id: 'e-2',
            provider: 'loki',
            source_id: 'loki-1',
            origin_observation_id: null,
            canonical_hash: 'def456',
            signal_type: 'log',
            service_id: 'payment',
            measurement_value: null,
            unit: null,
            redacted_snippet: 'payment returned 503',
            query_ref: 'loki_errors',
            provenance_reason: 'Probable dependence window',
            is_missing: false,
            is_stale: false,
          },
        ]);
      }
      if (url.includes('/lineage')) {
        return jsonRes({
          nodes: [
            { id: 'e-1', provider: 'prometheus', signal_type: 'metric:error_rate_5m', service_id: 'payment', canonical_hash: 'abc123', origin_observation_id: null, is_missing: false },
            { id: 'e-2', provider: 'loki', signal_type: 'log', service_id: 'payment', canonical_hash: 'def456', origin_observation_id: null, is_missing: false },
          ],
          edges: [
            { source: 'e-1', target: 'e-2', edge_type: 'PROBABLE_DEPENDENCE', rationale: 'Shared time window' },
          ],
        });
      }
      if (url.includes('/beliefs')) {
        return jsonRes([
          {
            sequence: 1,
            calibration_status: 'UNCALIBRATED',
            calibration_version: null,
            scorer_version: 'lineage-logodds-v1.0',
            data: { probabilities: { 'h-1': 0.65 }, independent_groups: 2, exact_echoes_collapsed: 3 },
            created_at: '2026-12-30T10:01:00Z',
          },
        ]);
      }
      if (url.includes('/decision')) {
        return jsonRes({
          status: 'DECIDED_TEST',
          outcome: 'TEST',
          payload: {
            reason_codes: ['UNCALIBRATED_BELIEF'],
            recommended_test_id: 'check_recent_traces',
            top_probability: 0.65,
            generation_mode: 'DEGRADED_TEMPLATE',
          },
          budget: { tests_used: 0, max_tests: 6, cost_used: 0, max_cost_units: 10 },
        });
      }
      if (url.includes('/tests/recommendations')) {
        return jsonRes({
          budget: { tests_used: 0, max_tests: 6, cost_used: 0, max_cost_units: 10 },
          tests: [
            {
              test_id: 'check_recent_traces',
              action_type: 'jaeger_recent_traces',
              applicable_components: ['gateway', 'checkout', 'payment'],
              read_only: true,
              cost_units: 1.2,
              timeout_seconds: 15,
            },
            {
              test_id: 'check_db_pool_usage',
              action_type: 'prometheus_template',
              applicable_components: ['checkout', 'gateway'],
              read_only: true,
              cost_units: 0.8,
              timeout_seconds: 10,
            },
          ],
        });
      }
      if (url.includes('/execute') && init?.method === 'POST') {
        return jsonRes({
          test_run_id: 'tr-1',
          test_id: 'check_recent_traces',
          status: 'COMPLETED',
          cost_units: 1.2,
          result: { status: 'no_matching_integration' },
        });
      }
      return jsonRes({ items: [], next_cursor: null });
    });

    renderApp();
    await waitFor(() => {
      expect(screen.getByText('Payment 5xx Spike')).toBeInTheDocument();
      expect(screen.getByText('Gateway Latency Rise')).toBeInTheDocument();
    });

    // Search filters live list
    fireEvent.change(screen.getByPlaceholderText(/Search title or service/i), {
      target: { value: 'payment' },
    });
    expect(screen.getByText('Payment 5xx Spike')).toBeInTheDocument();
    expect(screen.queryByText('Gateway Latency Rise')).not.toBeInTheDocument();

    // Open workbench in Guided mode (default)
    fireEvent.click(screen.getByRole('button', { name: /Open →/i }));
    await waitFor(() => {
      expect(screen.getByText(/What might be happening\?/i)).toBeInTheDocument();
    });
    expect(screen.queryByText('Rejected duplicate mechanism')).not.toBeInTheDocument();
    // Inapplicable checkout/gateway DB pool test is filtered out for payment service
    expect(screen.queryByText(/Database Pool Check/i)).not.toBeInTheDocument();

    // Switch to Expert mode — rejected cause and falsifier appear
    fireEvent.click(screen.getByRole('button', { name: 'Expert' }));
    await waitFor(() => {
      expect(screen.getByText('Rejected duplicate mechanism')).toBeInTheDocument();
    });
    expect(screen.getByText('payment_traces_all_200')).toBeInTheDocument();

    // Lineage treats PROBABLE_DEPENDENCE separately from exact copies
    fireEvent.click(screen.getByRole('button', { name: /Evidence Map/i }));
    await waitFor(() => {
      expect(screen.getByText(/Original proof \(2\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Repeated copy \(0\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Probable dependence \(1\)/i)).toBeInTheDocument();
    });

    // Test with no_matching_integration reports honest error instead of success
    fireEvent.click(screen.getByRole('button', { name: /Run this check/i }));
    await waitFor(() => {
      expect(screen.getByText(/did not return usable evidence/i)).toBeInTheDocument();
    });
  });

  it('shows dynamic simulation numbers & disclaimer in Benchmarks and handles logout error', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/me')) return jsonRes(adminUser);
      if (url.includes('/api/v1/auth/logout')) {
        return jsonRes(
          { code: 'SERVER_ERROR', message: 'Logout failed', request_id: 'r2', retryable: true },
          500,
        );
      }
      if (url.includes('/api/v1/evaluation/runs')) {
        return jsonRes({
          status: 'ok',
          runs: [
            {
              report_name: 'phase3_report.json',
              report: {
                execution_mode: 'SYNTHETIC_SIMULATOR',
                manifest_sha256: '9b1a728751a8ce9278bc',
                recommended_default_planner: 'two_step_risk_lookahead',
                toy_validation: {
                  greedy_eig_direct: { mean_cost: 3.0, accuracy: 1.0 },
                  trained_q_learning: { mean_cost: 1.2, accuracy: 1.0 },
                },
                b3_echo_ablation: {
                  single_observation_p_h1: 0.4627249357,
                  b3_naive_five_echo_p_h1: 0.9785783425,
                  lineage_five_echo_p_h1: 0.4627249357,
                },
                baselines_held_out: {
                  two_step_risk_lookahead: {
                    name: 'two_step_risk_lookahead',
                    utility: { mean: -3.45, low_95: -3.65, high_95: -3.25 },
                    mean_cost: 2.6,
                    mean_tests: 1.0,
                    selective_coverage: 0.9083,
                    selective_accuracy: 0.9248,
                    unknown_abstention_rate: 0.8364,
                  },
                },
                calibration: {
                  temperature: 1.0065,
                  n_samples: 600,
                  raw: { nll: 0.421, brier: 0.1581, ece_equal_count_10: 0.0257 },
                  calibrated: { nll: 0.4214, brier: 0.1581, ece_equal_count_10: 0.0384 },
                },
              },
            },
          ],
        });
      }
      return jsonRes({ items: [], next_cursor: null });
    });

    renderApp();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Benchmarks' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Benchmarks' }));
    await waitFor(() => {
      expect(screen.getByText(/Simulated Test Data/i)).toBeInTheDocument();
      expect(screen.getByText('97.9%')).toBeInTheDocument();
      expect(screen.getByText('46.3%')).toBeInTheDocument();
      expect(screen.getByText(/currently uses a separate heuristic/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    await waitFor(() => {
      expect(screen.getByText(/Sign-out failed\. Please retry\./i)).toBeInTheDocument();
    });
  });
});
