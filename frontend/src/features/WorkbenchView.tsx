import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ApiClientError,
  api,
  type AuthUserResponse,
  type EvidenceDTO,
  type IncidentSummary,
  type ReplayResponse,
} from '../api/client';
import { LineageGraphView } from './LineageGraphView';

interface WorkbenchViewProps {
  user: AuthUserResponse;
  incident: IncidentSummary;
  onBack: () => void;
}

export function WorkbenchView({ user, incident, onBack }: WorkbenchViewProps) {
  const queryClient = useQueryClient();
  const runId = incident.latest_run_id!;
  const canMutate = user.role === 'ADMIN' || user.role === 'ANALYST';

  const [centerTab, setCenterTab] = useState<'evidence' | 'lineage'>('evidence');
  const [evFilter, setEvFilter] = useState<'all' | 'prometheus' | 'loki' | 'jaeger' | 'manual'>('all');
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceDTO | null>(null);
  const [excludedIds, setExcludedIds] = useState<string[]>([]);
  const [replayResult, setReplayResult] = useState<ReplayResponse | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const hypsQ = useQuery({ queryKey: ['hyps', runId], queryFn: () => api.getHypotheses(runId) });
  const evQ = useQuery({ queryKey: ['ev', runId], queryFn: () => api.getEvidence(runId) });
  const linQ = useQuery({ queryKey: ['lineage', runId], queryFn: () => api.getLineage(runId) });
  const belQ = useQuery({ queryKey: ['beliefs', runId], queryFn: () => api.getBeliefs(runId) });
  const decQ = useQuery({ queryKey: ['decision', runId], queryFn: () => api.getDecision(runId) });
  const testsQ = useQuery({
    queryKey: ['tests', runId],
    queryFn: () => api.getTestRecommendations(runId),
  });

  const latestBelief = belQ.data && belQ.data.length > 0 ? belQ.data[belQ.data.length - 1] : null;
  const probsMap = latestBelief?.data.probabilities ?? {};
  const allEvidence = evQ.data ?? [];
  const filteredEv =
    evFilter === 'all' ? allEvidence : allEvidence.filter((e) => e.provider === evFilter);

  async function refreshAll() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['hyps', runId] }),
      queryClient.invalidateQueries({ queryKey: ['ev', runId] }),
      queryClient.invalidateQueries({ queryKey: ['lineage', runId] }),
      queryClient.invalidateQueries({ queryKey: ['beliefs', runId] }),
      queryClient.invalidateQueries({ queryKey: ['decision', runId] }),
      queryClient.invalidateQueries({ queryKey: ['tests', runId] }),
    ]);
  }

  async function handleReason() {
    if (!canMutate) return;
    setBusy(true);
    setActionError(null);
    setActionMsg(null);
    try {
      const res = await api.triggerReasoning(runId, user.csrf_token);
      setActionMsg(`Reasoning updated: outcome=${String(res.outcome ?? 'DONE')}`);
      await refreshAll();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : 'Reasoning request failed.');
    } finally {
      setBusy(false);
    }
  }

  async function handleRunTest(testId: string, cost: number) {
    if (!canMutate) return;
    if (!window.confirm(`Execute read-only test "${testId}" (estimated cost: ${cost} units)?`)) {
      return;
    }
    setBusy(true);
    setActionError(null);
    setActionMsg(null);
    try {
      const idem = `ui-${testId}-${Date.now()}`;
      await api.executeTest(runId, testId, incident.primary_service ?? 'gateway', user.csrf_token, idem);
      setActionMsg(`Executed read-only test "${testId}".`);
      await refreshAll();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : 'Test execution failed.');
    } finally {
      setBusy(false);
    }
  }

  async function handleWhatIfReplay() {
    if (!canMutate) return;
    setBusy(true);
    setActionError(null);
    try {
      const res = await api.replayWhatIf(runId, excludedIds, user.csrf_token);
      setReplayResult(res);
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : 'Replay failed.');
    } finally {
      setBusy(false);
    }
  }

  function toggleExclude(evId: string) {
    setExcludedIds((prev) =>
      prev.includes(evId) ? prev.filter((x) => x !== evId) : [...prev, evId],
    );
  }

  const decision = decQ.data;
  const budget = decision?.budget ?? testsQ.data?.budget ?? {};

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-[#E1DFDA] bg-white p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <button
            type="button"
            onClick={onBack}
            className="text-xs text-[#087E83] hover:underline mb-1 inline-block"
          >
            ← Back to Overview
          </button>
          <h2 className="text-base font-semibold text-[#17232B]">{incident.title}</h2>
          <p className="text-xs text-[#5D6C73] font-mono-id">
            service={incident.primary_service ?? 'unknown'} · status={incident.status} · run={runId.slice(0, 8)}…
            {decision?.payload?.generation_mode ? ` · ${decision.payload.generation_mode}` : ''}
            {latestBelief ? ` · ${latestBelief.calibration_status}` : ''}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right text-xs font-mono-id text-[#5D6C73]">
            <div>Tests: {String(budget.tests_used ?? 0)} / {String(budget.max_tests ?? 6)}</div>
            <div>Cost: {String(budget.cost_used ?? 0)} / {String(budget.max_cost_units ?? 10)}</div>
          </div>
          <button
            type="button"
            disabled={!canMutate || busy}
            onClick={handleReason}
            className="rounded-lg bg-[#087E83] px-3 py-2 text-xs font-medium text-white hover:bg-[#06696D] disabled:opacity-50"
          >
            {busy ? 'Running…' : 'Run Reasoning'}
          </button>
        </div>
      </div>

      {actionMsg && (
        <div className="rounded-lg border border-[#087E83]/40 bg-[#087E83]/8 px-3 py-2 text-xs text-[#065F63]">
          {actionMsg}
        </div>
      )}
      {actionError && (
        <div role="alert" className="rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 px-3 py-2 text-xs text-[#8B2F2F]">
          {actionError}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Left: Hypothesis Board + UNKNOWN */}
        <section className="xl:col-span-4 rounded-xl border border-[#E1DFDA] bg-white p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Hypotheses + UNKNOWN</h3>
            <span className="text-xs font-mono-id text-[#5D6C73]">
              rev {hypsQ.data?.revision ?? 0}
            </span>
          </div>
          {(hypsQ.data?.items ?? []).length === 0 ? (
            <p className="text-xs text-[#5D6C73] py-4">
              Click <strong>Run Reasoning</strong> to generate bounded distinct hypotheses.
            </p>
          ) : (
            <div className="space-y-2.5">
              {(hypsQ.data?.items ?? []).map((h) => {
                const p = probsMap[h.id] ?? 0;
                const replayP = replayResult?.probabilities[h.id];
                const pct = Math.round(p * 1000) / 10;
                return (
                  <article
                    key={h.id}
                    className={`rounded-lg border p-3 ${
                      h.is_unknown
                        ? 'border-[#A86516]/40 bg-[#FFFBF4]'
                        : h.status === 'REJECTED'
                          ? 'border-[#E1DFDA] bg-[#F6F5F2] opacity-70'
                          : 'border-[#E1DFDA] bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs mb-1">
                      <span className="font-mono-id font-medium text-[#17232B]">
                        [{h.causal_class}] {h.component}
                      </span>
                      <span className="font-mono-id font-semibold text-[#087E83]">
                        {pct.toFixed(1)}%
                      </span>
                    </div>
                    <p className="text-xs text-[#34434B] mb-2">{h.mechanism}</p>
                    <div className="h-1.5 w-full rounded bg-[#EFECE6] overflow-hidden mb-2">
                      <div
                        className="h-full transition-all"
                        style={{
                          width: `${Math.min(100, pct)}%`,
                          backgroundColor: h.is_unknown ? '#A86516' : '#087E83',
                        }}
                      />
                    </div>
                    <div className="flex flex-wrap gap-2 text-[11px] font-mono-id text-[#5D6C73]">
                      <span className="text-[#087E83]">+{h.claim_counts.support} sup</span>
                      <span className="text-[#B54C4C]">−{h.claim_counts.contradict} con</span>
                      <span>·{h.claim_counts.neutral} neu</span>
                      <span>?{h.claim_counts.missing} miss</span>
                    </div>
                    {replayP !== undefined && (
                      <p className="mt-1.5 text-[11px] font-mono-id text-[#6955A4]">
                        What-if replay: {(replayP * 100).toFixed(1)}% (no mutation)
                      </p>
                    )}
                    {h.rejection_reason && (
                      <p className="mt-1 text-[11px] text-[#8A510E]">{h.rejection_reason}</p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* Center: Evidence Ledger / Lineage DAG */}
        <section className="xl:col-span-5 rounded-xl border border-[#E1DFDA] bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1 rounded-lg bg-[#F6F5F2] p-1 text-xs">
              <button
                type="button"
                onClick={() => setCenterTab('evidence')}
                className={`px-3 py-1 rounded-md font-medium ${
                  centerTab === 'evidence' ? 'bg-white text-[#17232B] shadow-sm' : 'text-[#5D6C73]'
                }`}
              >
                Evidence ({allEvidence.length})
              </button>
              <button
                type="button"
                onClick={() => setCenterTab('lineage')}
                className={`px-3 py-1 rounded-md font-medium ${
                  centerTab === 'lineage' ? 'bg-white text-[#17232B] shadow-sm' : 'text-[#5D6C73]'
                }`}
              >
                Lineage DAG
              </button>
            </div>
            {centerTab === 'evidence' && (
              <div className="flex items-center gap-2">
                <select
                  value={evFilter}
                  onChange={(e) => setEvFilter(e.target.value as typeof evFilter)}
                  className="rounded border border-[#C9C6BE] bg-white px-2 py-1 text-xs"
                >
                  <option value="all">All providers</option>
                  <option value="prometheus">prometheus</option>
                  <option value="loki">loki</option>
                  <option value="jaeger">jaeger</option>
                  <option value="manual">manual</option>
                </select>
                {excludedIds.length > 0 && (
                  <button
                    type="button"
                    disabled={!canMutate || busy}
                    onClick={handleWhatIfReplay}
                    className="rounded bg-[#6955A4] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"
                  >
                    Replay ({excludedIds.length} excluded)
                  </button>
                )}
              </div>
            )}
          </div>

          {replayResult && (
            <div className="rounded-lg border border-[#6955A4]/40 bg-[#6955A4]/8 px-3 py-2 text-xs text-[#4C3B7E]">
              <strong>What-if replay (mutated=false):</strong> excluded {replayResult.excluded_evidence_count} item(s) → {replayResult.independent_groups} independent group(s), entropy {replayResult.entropy.toFixed(3)}.
            </div>
          )}

          {centerTab === 'lineage' ? (
            <LineageGraphView
              nodes={linQ.data?.nodes ?? []}
              edges={linQ.data?.edges ?? []}
              onSelectNode={(id) => {
                const found = allEvidence.find((e) => e.id === id);
                if (found) setSelectedEvidence(found);
              }}
            />
          ) : (
            <div className="space-y-2 max-h-[520px] overflow-y-auto pr-1">
              {filteredEv.map((ev) => {
                const isExcluded = excludedIds.includes(ev.id);
                return (
                  <div
                    key={ev.id}
                    className={`rounded-lg border p-2.5 text-xs flex items-start justify-between gap-2 ${
                      isExcluded ? 'border-[#6955A4]/50 bg-[#6955A4]/5' : 'border-[#E1DFDA] bg-white'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedEvidence(ev)}
                      className="text-left flex-1 min-w-0"
                    >
                      <div className="flex items-center gap-2 font-mono-id">
                        <span className="font-semibold text-[#087E83]">{ev.provider}</span>
                        <span className="truncate text-[#17232B]">{ev.signal_type}</span>
                        {ev.is_missing && (
                          <span className="rounded bg-[#A86516]/15 px-1.5 text-[10px] text-[#8A510E]">
                            MISSING
                          </span>
                        )}
                      </div>
                      <p className="text-[#5D6C73] truncate mt-0.5">
                        {ev.measurement_value !== null && ev.measurement_value !== undefined
                          ? `${ev.measurement_value.toFixed(4)} ${ev.unit ?? ''}`
                          : ev.redacted_snippet ?? '—'}
                      </p>
                    </button>
                    <label className="flex items-center gap-1 text-[10px] text-[#5D6C73] shrink-0">
                      <input
                        type="checkbox"
                        checked={isExcluded}
                        onChange={() => toggleExclude(ev.id)}
                      />
                      Skip
                    </label>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Right: Gate Decision & Allowlisted Tests */}
        <section className="xl:col-span-3 space-y-4">
          <div className="rounded-xl border border-[#E1DFDA] bg-white p-4 space-y-2">
            <h3 className="text-sm font-semibold">Decision Gate</h3>
            {decision?.outcome ? (
              <>
                <div className="inline-block rounded-md px-2.5 py-1 text-xs font-mono-id font-semibold bg-[#087E83]/12 text-[#065F63]">
                  {decision.outcome}
                </div>
                <p className="text-xs font-mono-id text-[#5D6C73]">
                  top={((decision.payload?.top_probability ?? 0) * 100).toFixed(1)}% · margin={((decision.payload?.margin ?? 0) * 100).toFixed(1)}%
                </p>
                <div className="flex flex-wrap gap-1 pt-1">
                  {(decision.payload?.reason_codes ?? []).map((code) => (
                    <span
                      key={code}
                      className="rounded border border-[#E1DFDA] bg-[#F6F5F2] px-1.5 py-0.5 text-[10px] font-mono-id text-[#34434B]"
                    >
                      {code}
                    </span>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-xs text-[#5D6C73]">No decision yet. Run reasoning to evaluate gate.</p>
            )}
          </div>

          <div className="rounded-xl border border-[#E1DFDA] bg-white p-4 space-y-2.5">
            <h3 className="text-sm font-semibold">Allowlisted Read-Only Tests</h3>
            <div className="space-y-2">
              {(testsQ.data?.tests ?? []).map((t) => {
                const isRec = decision?.payload?.recommended_test_id === t.test_id;
                return (
                  <div
                    key={t.test_id}
                    className={`rounded-lg border p-2.5 text-xs ${
                      isRec ? 'border-[#6955A4] bg-[#6955A4]/5' : 'border-[#E1DFDA]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono-id font-medium text-[#17232B] truncate">
                        {t.test_id}
                      </span>
                      <span className="font-mono-id text-[#5D6C73]">{t.cost_units}u</span>
                    </div>
                    {isRec && (
                      <p className="text-[10px] text-[#6955A4] font-medium mt-0.5">Recommended next</p>
                    )}
                    <button
                      type="button"
                      disabled={!canMutate || busy}
                      onClick={() => handleRunTest(t.test_id, t.cost_units)}
                      className="mt-2 w-full rounded border border-[#C9C6BE] bg-white px-2 py-1 text-xs font-medium hover:bg-[#F6F5F2] disabled:opacity-40"
                    >
                      Execute (read-only)
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      </div>

      {/* Evidence Detail Drawer Modal */}
      {selectedEvidence && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Evidence detail"
          className="fixed inset-0 z-50 bg-black/30 flex justify-end"
          onClick={() => setSelectedEvidence(null)}
        >
          <div
            className="w-full max-w-md bg-white h-full p-5 overflow-y-auto shadow-xl space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[#E1DFDA] pb-3">
              <h3 className="text-sm font-semibold">Redacted Evidence Record</h3>
              <button
                type="button"
                onClick={() => setSelectedEvidence(null)}
                className="rounded border border-[#C9C6BE] px-2 py-0.5 text-xs"
              >
                Close
              </button>
            </div>
            <dl className="space-y-2 text-xs">
              <div><dt className="text-[#5D6C73]">Evidence ID</dt><dd className="font-mono-id break-all">{selectedEvidence.id}</dd></div>
              <div><dt className="text-[#5D6C73]">Provider / Signal</dt><dd className="font-mono-id">{selectedEvidence.provider} · {selectedEvidence.signal_type}</dd></div>
              <div><dt className="text-[#5D6C73]">Service</dt><dd className="font-mono-id">{selectedEvidence.service_id ?? '—'}</dd></div>
              <div><dt className="text-[#5D6C73]">Trace / Span</dt><dd className="font-mono-id break-all">{selectedEvidence.trace_id ?? '—'} / {selectedEvidence.span_id ?? '—'}</dd></div>
              <div><dt className="text-[#5D6C73]">Canonical Hash</dt><dd className="font-mono-id break-all">{selectedEvidence.canonical_hash}</dd></div>
              <div><dt className="text-[#5D6C73]">Query Ref</dt><dd className="font-mono-id break-all">{selectedEvidence.query_ref ?? '—'}</dd></div>
              <div><dt className="text-[#5D6C73]">Provenance</dt><dd>{selectedEvidence.provenance_reason}</dd></div>
              <div>
                <dt className="text-[#5D6C73]">Measurement / Redacted Snippet</dt>
                <dd className="mt-1 rounded bg-[#F6F5F2] border border-[#E1DFDA] p-2.5 font-mono-id whitespace-pre-wrap break-all">
                  {selectedEvidence.measurement_value !== null && selectedEvidence.measurement_value !== undefined
                    ? `${selectedEvidence.measurement_value} ${selectedEvidence.unit ?? ''}`
                    : selectedEvidence.redacted_snippet ?? '—'}
                </dd>
              </div>
            </dl>
          </div>
        </div>
      )}
    </div>
  );
}
