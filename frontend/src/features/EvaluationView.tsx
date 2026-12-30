import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';

export function EvaluationView() {
  const evalQ = useQuery({
    queryKey: ['evaluation', 'runs'],
    queryFn: () => api.listEvaluationRuns(),
  });

  if (evalQ.isLoading) {
    return <p className="text-sm text-[#5D6C73]">Loading evaluation artifacts…</p>;
  }
  if (evalQ.isError) {
    return (
      <div role="alert" className="rounded-xl border border-[#B54C4C]/40 bg-white p-5 text-sm text-[#8B2F2F]">
        Unable to load evaluation runs.
      </div>
    );
  }
  if (!evalQ.data || evalQ.data.status === 'not_run' || evalQ.data.runs.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-[#E1DFDA] bg-white p-10 text-center text-sm text-[#5D6C73]">
        No computed evaluation artifact found. Run <code>ml/train.py</code> to generate real metrics (no fake charts).
      </div>
    );
  }

  const run = evalQ.data.runs[0];
  const r = run.report;
  const rows = Object.values(r.baselines_held_out);
  const maxAbsUtil = Math.max(...rows.map((x) => Math.abs(x.utility.mean)), 1);

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-[#A86516]/40 bg-[#FFFBF4] px-5 py-3 text-xs text-[#17232B]">
        <strong className="font-mono-id text-[#8A510E]">{r.execution_mode}</strong> — All numbers below are read directly from persisted <code>artifacts/phase3_report.json</code> (manifest SHA-256: <span className="font-mono-id">{r.manifest_sha256.slice(0, 12)}…</span>). {r.honest_conclusion}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-mono-id text-[#5D6C73]">RECOMMENDED DEFAULT</p>
          <p className="text-base font-semibold text-[#087E83] mt-1 font-mono-id">
            {r.recommended_default_planner}
          </p>
        </div>
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-mono-id text-[#5D6C73]">TOY PREP-CONTEXT (COST)</p>
          <p className="text-base font-semibold mt-1">
            Q-learning <span className="text-[#6955A4] font-mono-id">{r.toy_validation.trained_q_learning.mean_cost}</span> vs greedy <span className="font-mono-id">{r.toy_validation.greedy_eig_direct.mean_cost}</span>
          </p>
        </div>
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-mono-id text-[#5D6C73]">EXACT-ECHO DRIFT (B3 vs LINEAGE)</p>
          <p className="text-base font-semibold mt-1 font-mono-id">
            <span className="text-[#B54C4C]">+{r.b3_echo_ablation.b3_echo_drift.toFixed(4)}</span> → <span className="text-[#087E83]">{r.b3_echo_ablation.lineage_echo_drift.toFixed(4)}</span>
          </p>
        </div>
      </div>

      <section className="rounded-xl border border-[#E1DFDA] bg-white p-5 space-y-4">
        <h2 className="text-base font-semibold">Held-Out Baseline Comparison (n={r.calibration.n_samples})</h2>
        {/* Accessible SVG chart */}
        <div className="space-y-2">
          {rows.map((m) => {
            const pct = Math.max(4, Math.round((Math.abs(m.utility.mean) / maxAbsUtil) * 100));
            const isBest = m.name === r.recommended_default_planner;
            return (
              <div key={m.name} className="grid grid-cols-12 items-center gap-2 text-xs">
                <div className="col-span-4 sm:col-span-3 font-mono-id truncate">{m.name}</div>
                <div className="col-span-6 sm:col-span-7 bg-[#F6F5F2] rounded h-5 overflow-hidden">
                  <div
                    className="h-full rounded"
                    style={{
                      width: `${pct}%`,
                      backgroundColor: isBest ? '#087E83' : m.name === 'rl_tabular_q' ? '#6955A4' : '#7D8B92',
                    }}
                    title={`Mean utility: ${m.utility.mean}`}
                  />
                </div>
                <div className="col-span-2 font-mono-id text-right">{m.utility.mean.toFixed(2)}</div>
              </div>
            );
          })}
          <p className="text-[11px] text-[#5D6C73]">Shorter bar = better (less negative terminal risk + test cost utility).</p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-[#E1DFDA] text-[#5D6C73]">
                <th className="py-2 pr-3">Planner</th>
                <th className="py-2 pr-3">Utility (95% CI)</th>
                <th className="py-2 pr-3">Mean Cost</th>
                <th className="py-2 pr-3">Tests</th>
                <th className="py-2 pr-3">Coverage</th>
                <th className="py-2 pr-3">Sel. Acc</th>
                <th className="py-2">Unknown Abstain</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.name} className="border-b border-[#EFECE6] last:border-b-0">
                  <td className="py-2 pr-3 font-mono-id font-medium">{m.name}</td>
                  <td className="py-2 pr-3 font-mono-id">
                    {m.utility.mean.toFixed(2)} [{m.utility.low_95.toFixed(2)}, {m.utility.high_95.toFixed(2)}]
                  </td>
                  <td className="py-2 pr-3 font-mono-id">{m.mean_cost.toFixed(2)}</td>
                  <td className="py-2 pr-3 font-mono-id">{m.mean_tests.toFixed(2)}</td>
                  <td className="py-2 pr-3 font-mono-id">{(m.selective_coverage * 100).toFixed(1)}%</td>
                  <td className="py-2 pr-3 font-mono-id">{(m.selective_accuracy * 100).toFixed(1)}%</td>
                  <td className="py-2 font-mono-id">{(m.unknown_abstention_rate * 100).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="rounded-xl border border-[#E1DFDA] bg-white p-5">
        <h3 className="text-sm font-semibold mb-2">Calibration Metrics (Disjoint Test Split, 10 equal-count bins)</h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs font-mono-id">
          <div className="rounded-lg bg-[#F6F5F2] p-3">T = {r.calibration.temperature}</div>
          <div className="rounded-lg bg-[#F6F5F2] p-3">
            Raw ECE={r.calibration.raw.ece_equal_count_10} · NLL={r.calibration.raw.nll}
          </div>
          <div className="rounded-lg bg-[#F6F5F2] p-3">
            Cal ECE={r.calibration.calibrated.ece_equal_count_10} · NLL={r.calibration.calibrated.nll}
          </div>
        </div>
      </section>
    </div>
  );
}
