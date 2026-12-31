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
import {
  formatCausalClass,
  formatDecisionHeadline,
  formatIncidentStatus,
  formatProvider,
  formatReasonCode,
  formatSignalType,
  formatTestInfo,
} from '../utils/labels';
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

  const decision = decQ.data;
  const verdict = formatDecisionHeadline(decision?.outcome);
  const statusInfo = formatIncidentStatus(incident.status);
  const budget = decision?.budget ?? testsQ.data?.budget ?? {};
  const allTests = testsQ.data?.tests ?? [];
  const recTestId = decision?.payload?.recommended_test_id ?? null;
  const recommendedTest = allTests.find((t) => t.test_id === recTestId) ?? null;
  const otherTests = allTests.filter((t) => t.test_id !== recTestId);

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
      await api.triggerReasoning(runId, user.csrf_token);
      setActionMsg('Analysis complete — possible causes and recommendation updated.');
      await refreshAll();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : 'Could not analyze incident.');
    } finally {
      setBusy(false);
    }
  }

  async function handleRunTest(testId: string, cost: number) {
    if (!canMutate) return;
    const info = formatTestInfo(testId);
    if (!window.confirm(`Run read-only check "${info.title}" (uses ${cost} check units)?`)) {
      return;
    }
    setBusy(true);
    setActionError(null);
    setActionMsg(null);
    try {
      const idem = `ui-${testId}-${Date.now()}`;
      await api.executeTest(runId, testId, incident.primary_service ?? 'gateway', user.csrf_token, idem);
      setActionMsg(`Finished check: "${info.title}".`);
      await refreshAll();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : 'Check failed to run.');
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
      setActionError(err instanceof ApiClientError ? err.message : 'Comparison failed.');
    } finally {
      setBusy(false);
    }
  }

  function toggleExclude(evId: string) {
    setExcludedIds((prev) =>
      prev.includes(evId) ? prev.filter((x) => x !== evId) : [...prev, evId],
    );
  }

  const toneStyles: Record<string, string> = {
    teal: 'border-[#087E83]/40 bg-[#F2FAFA]',
    violet: 'border-[#6955A4]/35 bg-[#F6F4FB]',
    amber: 'border-[#A86516]/35 bg-[#FFFBF4]',
    red: 'border-[#B54C4C]/40 bg-[#FDF5F5]',
  };
  const badgeStyles: Record<string, string> = {
    teal: 'bg-[#087E83] text-white',
    violet: 'bg-[#6955A4] text-white',
    amber: 'bg-[#A86516] text-white',
    red: 'bg-[#B54C4C] text-white',
  };

  return (
    <div className="space-y-5">
      {/* Clean Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <button
            type="button"
            onClick={onBack}
            className="text-xs text-[#087E83] hover:underline mb-1 inline-block font-medium"
          >
            ← Back to Overview
          </button>
          <h1 className="text-xl font-semibold text-[#17232B]">{incident.title}</h1>
          <div className="flex flex-wrap items-center gap-2 mt-1.5 text-xs text-[#5D6C73]">
            <span>Service: <strong className="text-[#17232B]">{incident.primary_service ?? 'unknown'}</strong></span>
            <span>·</span>
            <span>{statusInfo.label}</span>
            {decision?.payload?.generation_mode === 'DEGRADED_TEMPLATE' && (
              <span className="rounded-full bg-[#E1DFDA]/70 px-2 py-0.5 text-[11px] font-medium text-[#34434B]">
                Offline Mode (No external AI)
              </span>
            )}
            {latestBelief?.calibration_status === 'UNCALIBRATED' && (
              <span className="rounded-full bg-[#A86516]/12 px-2 py-0.5 text-[11px] font-medium text-[#8A510E]">
                Estimates only (Uncalibrated)
              </span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right text-xs text-[#5D6C73]">
            <div>Checks used: <strong className="text-[#17232B]">{String(budget.tests_used ?? 0)} / {String(budget.max_tests ?? 6)}</strong></div>
            <div>Budget used: <strong className="text-[#17232B]">{String(budget.cost_used ?? 0)} / {String(budget.max_cost_units ?? 10)}</strong></div>
          </div>
          <button
            type="button"
            disabled={!canMutate || busy}
            onClick={handleReason}
            className="rounded-lg bg-[#087E83] px-4 py-2 text-xs font-medium text-white hover:bg-[#06696D] disabled:opacity-50"
          >
            {busy ? 'Analyzing…' : 'Analyze Incident'}
          </button>
        </div>
      </div>

      {/* Plain-English Verdict Banner */}
      <section className={`rounded-2xl border p-5 ${toneStyles[verdict.tone]}`}>
        <div className="flex flex-wrap items-center gap-2.5 mb-1.5">
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${badgeStyles[verdict.tone]}`}>
            {verdict.badge}
          </span>
          {decision?.payload?.top_probability !== undefined && (
            <span className="text-xs text-[#5D6C73]">
              Leading score: <strong className="text-[#17232B]">{(decision.payload.top_probability * 100).toFixed(0)}%</strong>
            </span>
          )}
        </div>
        <p className="text-base font-semibold text-[#17232B]">{verdict.headline}</p>
        <p className="text-sm text-[#34434B] mt-0.5">{verdict.summary}</p>

        {(decision?.payload?.reason_codes ?? []).length > 0 && (
          <ul className="mt-3 space-y-1 text-xs text-[#34434B] list-disc list-inside">
            {(decision?.payload?.reason_codes ?? []).map((code) => (
              <li key={code}>{formatReasonCode(code)}</li>
            ))}
          </ul>
        )}
      </section>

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

      {/* 3 clean columns */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        {/* Column 1: Possible Causes */}
        <section className="xl:col-span-4 rounded-2xl border border-[#E1DFDA] bg-white p-4 space-y-3">
          <div>
            <h2 className="text-sm font-semibold text-[#17232B]">Possible Causes</h2>
            <p className="text-xs text-[#5D6C73]">Ranked by supporting vs contradicting proof.</p>
          </div>

          {(hypsQ.data?.items ?? []).length === 0 ? (
            <p className="text-xs text-[#5D6C73] py-6 text-center border border-dashed border-[#E1DFDA] rounded-xl">
              Click <strong>Analyze Incident</strong> above to generate and compare causes.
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
                    className={`rounded-xl border p-3 ${
                      h.is_unknown
                        ? 'border-[#A86516]/35 bg-[#FFFBF4]'
                        : h.status === 'REJECTED'
                          ? 'border-[#E1DFDA] bg-[#F6F5F2] opacity-70'
                          : 'border-[#E1DFDA] bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs mb-1">
                      <span className="font-semibold text-[#17232B]">
                        {formatCausalClass(h.causal_class)}
                        {!h.is_unknown && (
                          <span className="font-normal text-[#5D6C73]"> · {h.component}</span>
                        )}
                      </span>
                      <span className="font-mono-id font-semibold text-[#087E83]">
                        {pct.toFixed(1)}%
                      </span>
                    </div>
                    <p className="text-xs text-[#34434B] mb-2">{h.mechanism}</p>
                    <div className="h-1.5 w-full rounded-full bg-[#EFECE6] overflow-hidden mb-2">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{
                          width: `${Math.min(100, pct)}%`,
                          backgroundColor: h.is_unknown ? '#A86516' : '#087E83',
                        }}
                      />
                    </div>
                    <div className="flex flex-wrap gap-3 text-[11px] text-[#5D6C73]">
                      <span className="text-[#087E83] font-medium">{h.claim_counts.support} supporting</span>
                      <span className="text-[#B54C4C] font-medium">{h.claim_counts.contradict} against</span>
                      {h.claim_counts.missing > 0 && <span>{h.claim_counts.missing} missing</span>}
                    </div>
                    {replayP !== undefined && (
                      <p className="mt-1.5 text-[11px] font-medium text-[#6955A4]">
                        Without skipped proof: {(replayP * 100).toFixed(1)}% (preview only)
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

        {/* Column 2: Evidence & Proof Map */}
        <section className="xl:col-span-5 rounded-2xl border border-[#E1DFDA] bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1 rounded-lg bg-[#F6F5F2] p-1 text-xs">
              <button
                type="button"
                onClick={() => setCenterTab('evidence')}
                className={`px-3 py-1 rounded-md font-medium ${
                  centerTab === 'evidence' ? 'bg-white text-[#17232B] shadow-sm' : 'text-[#5D6C73]'
                }`}
              >
                Collected Proof ({allEvidence.length})
              </button>
              <button
                type="button"
                onClick={() => setCenterTab('lineage')}
                className={`px-3 py-1 rounded-md font-medium ${
                  centerTab === 'lineage' ? 'bg-white text-[#17232B] shadow-sm' : 'text-[#5D6C73]'
                }`}
              >
                Proof Map
              </button>
            </div>
            {centerTab === 'evidence' && (
              <div className="flex items-center gap-2">
                <select
                  value={evFilter}
                  onChange={(e) => setEvFilter(e.target.value as typeof evFilter)}
                  className="rounded-lg border border-[#C9C6BE] bg-white px-2 py-1 text-xs"
                >
                  <option value="all">All sources</option>
                  <option value="prometheus">Metrics</option>
                  <option value="loki">Logs</option>
                  <option value="jaeger">Traces</option>
                  <option value="manual">Manual Notes</option>
                </select>
                {excludedIds.length > 0 && (
                  <button
                    type="button"
                    disabled={!canMutate || busy}
                    onClick={handleWhatIfReplay}
                    className="rounded-lg bg-[#6955A4] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"
                  >
                    Preview without ({excludedIds.length})
                  </button>
                )}
              </div>
            )}
          </div>

          {replayResult && (
            <div className="rounded-lg border border-[#6955A4]/35 bg-[#F6F4FB] px-3 py-2 text-xs text-[#4C3B7E] flex items-center justify-between gap-2">
              <span>
                <strong>Preview only (nothing saved):</strong> hiding {replayResult.excluded_evidence_count} item(s) leaves {replayResult.independent_groups} independent proof groups.
              </span>
              <button
                type="button"
                onClick={() => {
                  setReplayResult(null);
                  setExcludedIds([]);
                }}
                className="underline font-medium shrink-0"
              >
                Clear
              </button>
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
            <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
              {filteredEv.map((ev) => {
                const isExcluded = excludedIds.includes(ev.id);
                return (
                  <div
                    key={ev.id}
                    className={`rounded-xl border p-2.5 text-xs flex items-start justify-between gap-2 ${
                      isExcluded ? 'border-[#6955A4]/50 bg-[#6955A4]/5' : 'border-[#E1DFDA] bg-white'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedEvidence(ev)}
                      className="text-left flex-1 min-w-0"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-[#087E83]">
                          {formatProvider(ev.provider).split(' ')[0]}
                        </span>
                        <span className="truncate font-medium text-[#17232B]">
                          {formatSignalType(ev.signal_type)}
                        </span>
                        {ev.is_missing && (
                          <span className="rounded-full bg-[#A86516]/15 px-1.5 text-[10px] text-[#8A510E]">
                            No data
                          </span>
                        )}
                      </div>
                      <p className="text-[#5D6C73] truncate mt-0.5">
                        {ev.measurement_value !== null && ev.measurement_value !== undefined
                          ? `${ev.measurement_value.toFixed(3)} ${ev.unit ?? ''}`
                          : ev.redacted_snippet ?? '—'}
                      </p>
                    </button>
                    <label className="flex items-center gap-1 text-[10px] text-[#5D6C73] shrink-0 cursor-pointer" title="Exclude temporarily to preview score change">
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

        {/* Column 3: Recommended Next Step */}
        <section className="xl:col-span-3 space-y-4">
          <div className="rounded-2xl border border-[#E1DFDA] bg-white p-4 space-y-3">
            <h2 className="text-sm font-semibold text-[#17232B]">Next Step</h2>

            {recommendedTest ? (
              <div className="rounded-xl border border-[#6955A4]/50 bg-[#F6F4FB] p-3.5 space-y-2">
                <span className="inline-block text-[10px] font-semibold uppercase tracking-wide text-[#6955A4]">
                  Recommended check
                </span>
                <p className="text-sm font-semibold text-[#17232B]">
                  {formatTestInfo(recommendedTest.test_id).title}
                </p>
                <p className="text-xs text-[#34434B]">
                  {formatTestInfo(recommendedTest.test_id).description}
                </p>
                <p className="text-[11px] text-[#5D6C73]">
                  Read-only · Cost: <strong>{recommendedTest.cost_units}</strong> units
                </p>
                <button
                  type="button"
                  disabled={!canMutate || busy}
                  onClick={() => handleRunTest(recommendedTest.test_id, recommendedTest.cost_units)}
                  className="w-full rounded-lg bg-[#6955A4] px-3 py-2 text-xs font-medium text-white hover:bg-[#584590] disabled:opacity-40"
                >
                  Run this check
                </button>
              </div>
            ) : (
              <p className="text-xs text-[#5D6C73]">
                No specific check recommended yet. Click <strong>Analyze Incident</strong> or pick a manual check below.
              </p>
            )}

            <details className="pt-1">
              <summary className="text-xs font-medium text-[#5D6C73] cursor-pointer hover:text-[#17232B]">
                More diagnostic checks ({otherTests.length})
              </summary>
              <div className="space-y-2 mt-2.5">
                {otherTests.map((t) => {
                  const info = formatTestInfo(t.test_id);
                  return (
                    <div key={t.test_id} className="rounded-lg border border-[#E1DFDA] p-2.5 text-xs space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[#17232B]">{info.title}</span>
                        <span className="text-[#5D6C73]">{t.cost_units}u</span>
                      </div>
                      <p className="text-[11px] text-[#5D6C73]">{info.description}</p>
                      <button
                        type="button"
                        disabled={!canMutate || busy}
                        onClick={() => handleRunTest(t.test_id, t.cost_units)}
                        className="w-full rounded border border-[#C9C6BE] bg-white px-2 py-1 text-xs font-medium hover:bg-[#F6F5F2] disabled:opacity-40"
                      >
                        Run read-only check
                      </button>
                    </div>
                  );
                })}
              </div>
            </details>
          </div>
        </section>
      </div>

      {/* Evidence Detail Drawer */}
      {selectedEvidence && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Evidence detail"
          className="fixed inset-0 z-50 bg-black/30 flex justify-end"
          onClick={() => setSelectedEvidence(null)}
        >
          <div
            className="w-full max-w-md bg-white h-full p-5 overflow-y-auto shadow-xl space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[#E1DFDA] pb-3">
              <h3 className="text-sm font-semibold text-[#17232B]">Proof Details</h3>
              <button
                type="button"
                onClick={() => setSelectedEvidence(null)}
                className="rounded-lg border border-[#C9C6BE] px-2.5 py-1 text-xs hover:bg-[#F6F5F2]"
              >
                Close
              </button>
            </div>

            <div className="space-y-2 text-sm">
              <p className="font-semibold text-[#17232B]">
                {formatSignalType(selectedEvidence.signal_type)}
              </p>
              <p className="text-xs text-[#5D6C73]">
                From <strong>{formatProvider(selectedEvidence.provider)}</strong> · Service:{' '}
                <strong>{selectedEvidence.service_id ?? '—'}</strong>
              </p>
              <div className="rounded-xl bg-[#F6F5F2] border border-[#E1DFDA] p-3 text-xs font-mono-id whitespace-pre-wrap break-all">
                {selectedEvidence.measurement_value !== null && selectedEvidence.measurement_value !== undefined
                  ? `${selectedEvidence.measurement_value} ${selectedEvidence.unit ?? ''}`
                  : selectedEvidence.redacted_snippet ?? 'No content recorded.'}
              </div>
              <p className="text-xs text-[#34434B]">{selectedEvidence.provenance_reason}</p>
            </div>

            <details className="rounded-lg border border-[#E1DFDA] p-3 text-xs">
              <summary className="cursor-pointer font-medium text-[#5D6C73]">
                Technical provenance details
              </summary>
              <dl className="space-y-2 mt-2.5">
                <div><dt className="text-[#5D6C73]">Observation ID</dt><dd className="font-mono-id break-all">{selectedEvidence.id}</dd></div>
                <div><dt className="text-[#5D6C73]">Trace / Span ID</dt><dd className="font-mono-id break-all">{selectedEvidence.trace_id ?? '—'} / {selectedEvidence.span_id ?? '—'}</dd></div>
                <div><dt className="text-[#5D6C73]">Fingerprint Hash</dt><dd className="font-mono-id break-all">{selectedEvidence.canonical_hash}</dd></div>
                <div><dt className="text-[#5D6C73]">Query Reference</dt><dd className="font-mono-id break-all">{selectedEvidence.query_ref ?? '—'}</dd></div>
              </dl>
            </details>
          </div>
        </div>
      )}
    </div>
  );
}
