import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { formatPlannerName } from '../utils/labels';

export function EvaluationView() {
  const evalQ = useQuery({
    queryKey: ['evaluation', 'runs'],
    queryFn: () => api.listEvaluationRuns(),
  });

  if (evalQ.isLoading) {
    return (
      <p role="status" className="text-sm text-[#5d7166]">
        Loading benchmark results…
      </p>
    );
  }
  if (evalQ.isError) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-[#B54C4C]/40 bg-white p-5 text-sm text-[#8B2F2F]"
      >
        Unable to load benchmark results.
      </div>
    );
  }
  if (!evalQ.data || evalQ.data.status === 'not_run' || evalQ.data.runs.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-[#d9e1d8] bg-white p-10 text-center space-y-1">
        <p className="text-sm font-medium text-[#19362d]">No benchmark results yet</p>
        <p className="text-xs text-[#5d7166]">
          No computed evaluation artifact found. Run <code>ml/train.py</code> to generate real
          metrics — we never display fake charts.
        </p>
      </div>
    );
  }

  const run = evalQ.data.runs[0];
  const r = run.report;
  const rows = Object.values(r.baselines_held_out);
  const maxAbsUtil = Math.max(...rows.map((x) => Math.abs(x.utility.mean)), 1);

  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-[#A86516]/35 bg-[#FFFBF4] px-5 py-4 text-sm text-[#17232B] space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full bg-[#A86516] px-2.5 py-0.5 text-[11px] font-medium text-white">
            Simulated Test Data
          </span>
          <span className="text-xs text-[#8A510E]">Not real production outages</span>
        </div>
        <p className="text-sm pt-1">
          Across <strong>{r.calibration.n_samples} held-out test scenarios</strong>,{' '}
          <strong>{formatPlannerName(r.recommended_default_planner)}</strong> performed best in this
          report. The deployed investigation planner currently uses a separate heuristic; these
          research results do not establish live performance.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="rounded-2xl border border-[#dce2da] bg-white p-5 space-y-1">
          <p className="text-xs font-medium text-[#5d7166]">Echo-Proof Protection</p>
          <p className="text-lg font-semibold text-[#19362d]">
            <span className="text-[#B54C4C]">
              {(r.b3_echo_ablation.b3_naive_five_echo_p_h1 * 100).toFixed(1)}%
            </span>{' '}
            naive →{' '}
            <span className="text-[#17685b]">
              {(r.b3_echo_ablation.lineage_five_echo_p_h1 * 100).toFixed(1)}%
            </span>{' '}
            lineage
          </p>
          <p className="text-xs text-[#64746d]">
            When the exact same alert is repeated 5 times, naive scoring jumps wildly. The lineage
            model avoids counting identical observations as fresh confirmation.
          </p>
        </div>

        <div className="rounded-2xl border border-[#dce2da] bg-white p-5 space-y-1">
          <p className="text-xs font-medium text-[#5d7166]">Smart Check Ordering (Toy Test)</p>
          <p className="text-lg font-semibold text-[#19362d]">
            <span className="text-[#6955A4]">{r.toy_validation.trained_q_learning.mean_cost}</span>{' '}
            cost vs{' '}
            <span className="text-[#5d7166]">{r.toy_validation.greedy_eig_direct.mean_cost}</span>{' '}
            brute-force
          </p>
          <p className="text-xs text-[#64746d]">
            In this toy experiment, the learned policy achieved{' '}
            {(r.toy_validation.trained_q_learning.accuracy * 100).toFixed(0)}% accuracy. This is not
            a live production result.
          </p>
        </div>

        <div className="rounded-2xl border border-[#dce2da] bg-white p-5 space-y-1">
          <p className="text-xs font-medium text-[#5d7166]">Best strategy in simulation</p>
          <p className="text-lg font-semibold text-[#17685b]">
            {formatPlannerName(r.recommended_default_planner)}
          </p>
          <p className="text-xs text-[#64746d]">
            Results reflect the recorded simulation. The live planner is not yet connected to this
            trained policy.
          </p>
        </div>
      </div>

      <section className="rounded-2xl border border-[#dce2da] bg-white p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-[#19362d]">Strategy Comparison</h2>
          <p className="text-xs text-[#5d7166]">
            Shorter bar = better (less negative score combining investigation cost and avoiding
            wrong guesses or unnecessary pauses).
          </p>
        </div>

        <div className="space-y-3">
          {rows.map((m) => {
            const pct = Math.max(4, Math.round((Math.abs(m.utility.mean) / maxAbsUtil) * 100));
            const isBest = m.name === r.recommended_default_planner;
            return (
              <div key={m.name} className="grid grid-cols-12 items-center gap-3 text-xs">
                <div className="col-span-5 sm:col-span-4 font-medium text-[#17232B]">
                  {formatPlannerName(m.name)}
                </div>
                <div className="col-span-5 sm:col-span-6 bg-[#eef1ec] rounded-full h-4 overflow-hidden">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${pct}%`,
                      backgroundColor: isBest
                        ? '#17685b'
                        : m.name === 'rl_tabular_q'
                          ? '#6955A4'
                          : '#9aa8a0',
                    }}
                  />
                </div>
                <div className="col-span-2 font-mono-id text-right text-[#34434B]">
                  {m.utility.mean.toFixed(2)}
                </div>
              </div>
            );
          })}
        </div>

        <details className="pt-2">
          <summary className="text-xs font-medium text-[#5d7166] cursor-pointer hover:text-[#17232B]">
            Show full statistical table &amp; calibration numbers
          </summary>
          <div className="overflow-x-auto mt-3 space-y-3">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#dce2da] text-[#5d7166]">
                  <th className="py-2 pr-3">Strategy</th>
                  <th className="py-2 pr-3">Score (95% CI)</th>
                  <th className="py-2 pr-3">Avg Cost</th>
                  <th className="py-2 pr-3">Avg Checks</th>
                  <th className="py-2 pr-3">Coverage</th>
                  <th className="py-2 pr-3">Accuracy</th>
                  <th className="py-2">Unknown Paused</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.name} className="border-b border-[#eef1ec] last:border-b-0">
                    <td className="py-2 pr-3 font-medium">{formatPlannerName(m.name)}</td>
                    <td className="py-2 pr-3 font-mono-id">
                      {m.utility.mean.toFixed(2)} [{m.utility.low_95.toFixed(2)},{' '}
                      {m.utility.high_95.toFixed(2)}]
                    </td>
                    <td className="py-2 pr-3 font-mono-id">{m.mean_cost.toFixed(2)}</td>
                    <td className="py-2 pr-3 font-mono-id">{m.mean_tests.toFixed(2)}</td>
                    <td className="py-2 pr-3 font-mono-id">
                      {(m.selective_coverage * 100).toFixed(1)}%
                    </td>
                    <td className="py-2 pr-3 font-mono-id">
                      {(m.selective_accuracy * 100).toFixed(1)}%
                    </td>
                    <td className="py-2 font-mono-id">
                      {(m.unknown_abstention_rate * 100).toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-[11px] font-mono-id text-[#5d7166]">
              Calibration (n={r.calibration.n_samples}): T={r.calibration.temperature} · Raw ECE=
              {r.calibration.raw.ece_equal_count_10} · Cal ECE=
              {r.calibration.calibrated.ece_equal_count_10} · Manifest{' '}
              {r.manifest_sha256.slice(0, 12)}…
            </p>
          </div>
        </details>
      </section>
    </div>
  );
}
