/**
 * Plain-English display helpers translating technical backend codes into clear,
 * approachable UI labels while keeping exact codes available in technical details.
 */

export function formatRole(role: string): string {
  switch (role) {
    case 'ADMIN':
      return 'Admin';
    case 'ANALYST':
      return 'Analyst';
    case 'VIEWER':
      return 'Read-only Viewer';
    case 'LAB_CONTROLLER':
      return 'Lab Controller';
    default:
      return role;
  }
}

export function formatProvider(provider: string): string {
  switch (provider.toLowerCase()) {
    case 'prometheus':
      return 'Metrics (Prometheus)';
    case 'loki':
      return 'Logs (Loki)';
    case 'jaeger':
      return 'Traces (Jaeger)';
    case 'alertmanager':
      return 'Alerts (Alertmanager)';
    case 'topology':
      return 'Service Map';
    case 'manual':
      return 'Manual Note';
    default:
      return provider;
  }
}

export function formatCausalClass(cls: string): string {
  switch (cls.toUpperCase()) {
    case 'DEPENDENCY':
      return 'Connected Service';
    case 'RESOURCE':
      return 'Resource / Database';
    case 'CODE_CONFIG':
      return 'Code or Config Change';
    case 'NETWORK':
      return 'Network / Gateway';
    case 'EXTERNAL':
      return 'External Traffic';
    case 'UNKNOWN':
      return 'Unknown / Other';
    default:
      return cls;
  }
}

export function formatIncidentStatus(status: string): { label: string; tone: 'open' | 'cleared' | 'neutral' } {
  if (status === 'OPEN') return { label: 'Needs Review', tone: 'open' };
  if (status === 'ALERT_RESOLVED') return { label: 'Alert Cleared (Cause Unverified)', tone: 'cleared' };
  return { label: status.replace(/_/g, ' '), tone: 'neutral' };
}

export function formatHealthStatus(status: string): { label: string; ok: boolean } {
  switch (status) {
    case 'HEALTHY':
      return { label: 'Connected', ok: true };
    case 'CONFIGURED':
      return { label: 'Ready', ok: true };
    case 'UNVERIFIED':
      return { label: 'Not checked yet', ok: false };
    case 'UNREACHABLE':
      return { label: 'Offline / Unreachable', ok: false };
    default:
      return { label: status.replace(/_/g, ' '), ok: false };
  }
}

export function formatDecisionHeadline(outcome?: string): {
  badge: string;
  headline: string;
  summary: string;
  tone: 'teal' | 'amber' | 'violet' | 'red';
} {
  switch (outcome) {
    case 'SELECT':
      return {
        badge: 'Root Cause Identified',
        headline: 'Strong, verified evidence points to one cause.',
        summary: 'All confidence, margin, and calibration checks passed.',
        tone: 'teal',
      };
    case 'SYNTHESIZE':
      return {
        badge: 'Combined Cause Identified',
        headline: 'Multiple linked causes explain this incident together.',
        summary: 'Backed by joint causal evidence rather than adding probabilities.',
        tone: 'teal',
      };
    case 'TEST':
      return {
        badge: 'Needs One More Check',
        headline: 'Holding off on a final answer — run a quick check first.',
        summary: 'A low-cost read-only check will help confirm what happened safely.',
        tone: 'violet',
      };
    case 'ABSTAIN':
      return {
        badge: 'Cannot Confirm Yet',
        headline: 'Not enough reliable proof to name a root cause.',
        summary: 'We prefer an honest pause over a confident guess.',
        tone: 'amber',
      };
    default:
      return {
        badge: 'Ready to Analyze',
        headline: 'Evidence is ready for review.',
        summary: 'Click "Analyze Incident" to compare possible causes and see next steps.',
        tone: 'amber',
      };
  }
}

export function formatReasonCode(code: string): string {
  switch (code) {
    case 'UNCALIBRATED_BELIEF':
      return 'Scores are estimates only (not yet calibrated on real past outages), so we will not auto-confirm.';
    case 'PREPARATORY_TEST_RECOMMENDED':
      return 'Checking where the proof came from first helps avoid wasted effort.';
    case 'POSITIVE_NET_RISK_REDUCTION':
      return 'Running the suggested check lowers uncertainty more than it costs.';
    case 'TIE_NO_SELECT':
      return 'Two causes look equally likely — refusing to guess between them.';
    case 'UNKNOWN_LEADS':
      return 'Unlisted / unknown cause is currently the top possibility.';
    case 'INSUFFICIENT_EVIDENCE_COVERAGE':
      return 'Too few distinct data points collected so far.';
    case 'CRITICAL_CONTRADICTION':
      return 'A key piece of evidence directly contradicts the top candidate.';
    case 'BUDGET_EXHAUSTED':
      return 'Maximum checks or budget for this investigation have been used.';
    case 'CALIBRATED_THRESHOLD_MET':
      return 'Calibrated score, margin, and coverage checks all passed.';
    case 'EXPLICIT_JOINT_THRESHOLD_MET':
      return 'Joint causal explanation met the confirmation threshold.';
    default:
      return code.replace(/_/g, ' ').toLowerCase();
  }
}

export function formatTestInfo(testId: string): { title: string; description: string } {
  switch (testId) {
    case 'check_provenance_source':
      return {
        title: 'Verify proof origins',
        description: 'Confirm whether evidence comes from independent sources or repeated copies.',
      };
    case 'check_service_error_rate':
      return {
        title: 'Check error rate',
        description: 'Read the latest 5xx error percentage from metrics.',
      };
    case 'check_service_latency_p95':
      return {
        title: 'Check response speed',
        description: 'Read slow-request (p95) response time from metrics.',
      };
    case 'check_db_pool_usage':
      return {
        title: 'Check database pool',
        description: 'See whether database connections are running full.',
      };
    case 'check_recent_error_logs':
      return {
        title: 'Inspect recent error logs',
        description: 'Fetch the latest redacted error messages for this service.',
      };
    case 'check_recent_traces':
      return {
        title: 'Inspect request traces',
        description: 'Follow recent slow or failing requests across services.',
      };
    default:
      return { title: testId.replace(/_/g, ' '), description: 'Read-only diagnostic check.' };
  }
}

export function formatEventTitle(outcome: string): string {
  switch (outcome) {
    case 'ALERT_INGESTED':
      return 'Alert received';
    case 'INVESTIGATION_STARTED':
      return 'Investigation started';
    case 'EVIDENCE_COLLECTED':
      return 'Live data collected';
    case 'ALERT_RESOLVED_NOTICE':
      return 'Alert cleared (cause still unverified)';
    case 'TEST_COMPLETED':
      return 'Diagnostic check completed';
    case 'TEST':
      return 'Decision: run another check';
    case 'SELECT':
      return 'Decision: root cause identified';
    case 'SYNTHESIZE':
      return 'Decision: combined cause identified';
    case 'ABSTAIN':
      return 'Decision: not enough proof yet';
    default:
      return outcome.replace(/_/g, ' ');
  }
}

export function formatPlannerName(name: string): string {
  switch (name) {
    case 'two_step_risk_lookahead':
      return '2-Step Lookahead (Recommended)';
    case 'rl_tabular_q':
      return 'RL Policy (Experimental)';
    case 'greedy_eig':
      return 'Greedy Next-Check';
    case 'random':
      return 'Random Checks';
    case 'cheapest':
      return 'Cheapest First';
    default:
      return name.replace(/_/g, ' ');
  }
}

export function formatSignalType(signal: string): string {
  switch (signal) {
    case 'metric:error_rate_5m':
      return 'Error rate (5m)';
    case 'metric:request_rate_1m':
      return 'Request volume (1m)';
    case 'metric:latency_p95_seconds_5m':
      return 'Response time p95';
    case 'metric:db_pool_in_use':
      return 'DB connections in use';
    case 'metric:service_up':
      return 'Service health (up)';
    case 'log':
      return 'Error log';
    case 'trace':
      return 'Request trace';
    default:
      return signal.replace(/^metric:/, '').replace(/_/g, ' ');
  }
}
