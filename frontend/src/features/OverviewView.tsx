import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type IncidentSummary } from '../api/client';
import { formatIncidentStatus } from '../utils/labels';

interface OverviewViewProps {
  workspaceId: string;
  onOpenIncident: (incident: IncidentSummary) => void;
}

export function OverviewView({ workspaceId, onOpenIncident }: OverviewViewProps) {
  const [statusFilter, setStatusFilter] = useState<string>('');

  const incidentsQuery = useQuery({
    queryKey: ['incidents', workspaceId, statusFilter],
    queryFn: () => api.listIncidents(statusFilter || undefined),
  });
  const integrationsQuery = useQuery({
    queryKey: ['integrations', workspaceId],
    queryFn: () => api.listIntegrations(),
  });

  const incidents = incidentsQuery.data?.items ?? [];
  const integrations = integrationsQuery.data?.items ?? [];
  const healthyCount = integrations.filter((i) => i.health_status === 'HEALTHY').length;
  const totalEvidence = incidents.reduce((sum, i) => sum + i.unique_evidence_count, 0);

  return (
    <div className="space-y-6">
      {/* Simple 3-step visual guide for newcomers */}
      <section className="rounded-2xl border border-[#E1DFDA] bg-white p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2 mb-4">
          <div>
            <h1 className="text-lg font-semibold text-[#17232B]">How ECHO-PROOF investigates</h1>
            <p className="text-sm text-[#5D6C73]">
              Instead of guessing from noisy alerts, every incident follows three clear steps.
            </p>
          </div>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="rounded-xl bg-[#F6F5F2] p-3.5 flex items-start gap-3">
            <span className="h-6 w-6 rounded-full bg-[#087E83] text-white font-semibold flex items-center justify-center shrink-0">
              1
            </span>
            <div>
              <p className="font-semibold text-[#17232B]">Alert arrives</p>
              <p className="text-[#5D6C73] mt-0.5">
                Monitoring flags an outage; repeated copies of the same alert are grouped together.
              </p>
            </div>
          </div>
          <div className="rounded-xl bg-[#F6F5F2] p-3.5 flex items-start gap-3">
            <span className="h-6 w-6 rounded-full bg-[#087E83] text-white font-semibold flex items-center justify-center shrink-0">
              2
            </span>
            <div>
              <p className="font-semibold text-[#17232B]">Collect unique proof</p>
              <p className="text-[#5D6C73] mt-0.5">
                We pull real metrics, logs, and traces — and ignore duplicate echoes so scores stay honest.
              </p>
            </div>
          </div>
          <div className="rounded-xl bg-[#F6F5F2] p-3.5 flex items-start gap-3">
            <span className="h-6 w-6 rounded-full bg-[#6955A4] text-white font-semibold flex items-center justify-center shrink-0">
              3
            </span>
            <div>
              <p className="font-semibold text-[#17232B]">Recommend or pause</p>
              <p className="text-[#5D6C73] mt-0.5">
                Confirm a cause only when strongly backed — otherwise suggest one quick check or pause honestly.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Clean key numbers */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-medium text-[#5D6C73]">Incidents Tracked</p>
          <p className="text-2xl font-semibold mt-1 text-[#17232B]">{incidents.length}</p>
          <p className="text-xs text-[#5D6C73] mt-0.5">Grouped from monitoring alerts</p>
        </div>
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-medium text-[#5D6C73]">Unique Evidence Collected</p>
          <p className="text-2xl font-semibold mt-1 text-[#087E83]">{totalEvidence}</p>
          <p className="text-xs text-[#5D6C73] mt-0.5">Repeated copies ignored automatically</p>
        </div>
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-medium text-[#5D6C73]">Data Sources Connected</p>
          <p className="text-2xl font-semibold mt-1 text-[#17232B]">
            {healthyCount} / {integrations.length}
          </p>
          <p className="text-xs text-[#5D6C73] mt-0.5">Metrics, logs, traces & alerts</p>
        </div>
      </div>

      {/* Incidents list */}
      <section className="rounded-2xl border border-[#E1DFDA] bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-base font-semibold">Recent Incidents</h2>
            <p className="text-xs text-[#5D6C73]">
              Open any incident to see possible causes, supporting proof, and recommended next steps.
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs text-[#5D6C73]">
            <span>Show</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-[#C9C6BE] bg-white px-2.5 py-1.5 text-xs text-[#17232B]"
            >
              <option value="">All incidents</option>
              <option value="OPEN">Needs Review</option>
              <option value="ALERT_RESOLVED">Alert Cleared</option>
            </select>
          </label>
        </div>

        {incidentsQuery.isLoading && (
          <p className="text-sm text-[#5D6C73] py-6">Loading incidents…</p>
        )}

        {incidentsQuery.isError && (
          <div role="alert" className="rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 p-3 text-sm text-[#8B2F2F]">
            Could not load incidents right now.{' '}
            <button type="button" onClick={() => incidentsQuery.refetch()} className="underline font-medium">
              Try again
            </button>
          </div>
        )}

        {incidentsQuery.data && incidents.length === 0 && (
          <div className="py-10 text-center border border-dashed border-[#E1DFDA] rounded-xl space-y-1">
            <p className="text-sm font-medium text-[#17232B]">All quiet — no incidents right now</p>
            <p className="text-xs text-[#5D6C73]">
              New alerts from your connected monitoring tools will appear here automatically.
            </p>
          </div>
        )}

        {incidents.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#E1DFDA] text-xs text-[#5D6C73]">
                  <th className="py-2 pr-3 font-medium">Incident</th>
                  <th className="py-2 pr-3 font-medium">Service</th>
                  <th className="py-2 pr-3 font-medium">Urgency</th>
                  <th className="py-2 pr-3 font-medium">Proof Collected</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => {
                  const st = formatIncidentStatus(inc.status);
                  return (
                    <tr key={inc.id} className="border-b border-[#EFECE6] last:border-b-0">
                      <td className="py-3.5 pr-3 font-medium text-[#17232B]">{inc.title}</td>
                      <td className="py-3.5 pr-3 text-xs text-[#34434B]">
                        {inc.primary_service ?? '—'}
                      </td>
                      <td className="py-3.5 pr-3">
                        <span
                          className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                            inc.severity === 'critical'
                              ? 'bg-[#B54C4C]/12 text-[#8B2F2F]'
                              : 'bg-[#A86516]/12 text-[#8A510E]'
                          }`}
                        >
                          {inc.severity}
                        </span>
                      </td>
                      <td className="py-3.5 pr-3 text-xs text-[#34434B]">
                        <span className="font-semibold text-[#087E83]">{inc.unique_evidence_count}</span>{' '}
                        unique
                        <span className="text-[#5D6C73]"> ({inc.alert_deliveries} alert{inc.alert_deliveries === 1 ? '' : 's'})</span>
                      </td>
                      <td className="py-3.5 pr-3">
                        <span
                          className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${
                            st.tone === 'open'
                              ? 'bg-[#A86516]/12 text-[#8A510E]'
                              : 'bg-[#E1DFDA]/60 text-[#34434B]'
                          }`}
                        >
                          {st.label}
                        </span>
                      </td>
                      <td className="py-3.5 text-right">
                        <button
                          type="button"
                          disabled={!inc.latest_run_id}
                          onClick={() => onOpenIncident(inc)}
                          className="rounded-lg bg-[#087E83] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#06696D] disabled:opacity-40"
                        >
                          Open →
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
