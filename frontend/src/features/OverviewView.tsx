import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type IncidentSummary } from '../api/client';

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

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-mono-id uppercase text-[#5D6C73]">Active Incidents</p>
          <p className="text-2xl font-semibold mt-1 text-[#17232B]">{incidents.length}</p>
        </div>
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-mono-id uppercase text-[#5D6C73]">Unique Evidence Rows</p>
          <p className="text-2xl font-semibold mt-1 text-[#087E83]">
            {incidents.reduce((sum, i) => sum + i.unique_evidence_count, 0)}
          </p>
        </div>
        <div className="rounded-xl border border-[#E1DFDA] bg-white p-4">
          <p className="text-xs font-mono-id uppercase text-[#5D6C73]">Healthy Integrations</p>
          <p className="text-2xl font-semibold mt-1 text-[#17232B]">
            {healthyCount} / {integrations.length}
          </p>
        </div>
      </div>

      <section className="rounded-xl border border-[#E1DFDA] bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-base font-semibold">Incidents</h2>
            <p className="text-xs text-[#5D6C73]">
              Live alerts ingested via authenticated Alertmanager webhooks (deliveries vs unique evidence).
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs text-[#5D6C73]">
            <span>Status</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-[#C9C6BE] bg-white px-2.5 py-1.5 text-xs text-[#17232B]"
            >
              <option value="">All</option>
              <option value="OPEN">OPEN</option>
              <option value="ALERT_RESOLVED">ALERT_RESOLVED</option>
            </select>
          </label>
        </div>

        {incidentsQuery.isLoading && (
          <p className="text-sm text-[#5D6C73] py-6">Loading incidents…</p>
        )}

        {incidentsQuery.isError && (
          <div role="alert" className="rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 p-3 text-sm text-[#8B2F2F]">
            Failed to load incidents.{' '}
            <button type="button" onClick={() => incidentsQuery.refetch()} className="underline">
              Retry
            </button>
          </div>
        )}

        {incidentsQuery.data && incidents.length === 0 && (
          <p className="text-sm text-[#5D6C73] py-10 text-center border border-dashed border-[#E1DFDA] rounded-lg">
            No incidents ingested in this workspace yet. Trigger a real lab alert to begin investigation.
          </p>
        )}

        {incidents.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#E1DFDA] text-xs text-[#5D6C73]">
                  <th className="py-2 pr-3 font-medium">Title</th>
                  <th className="py-2 pr-3 font-medium">Service</th>
                  <th className="py-2 pr-3 font-medium">Severity</th>
                  <th className="py-2 pr-3 font-medium">Deliveries / Evidence</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => (
                  <tr key={inc.id} className="border-b border-[#EFECE6] last:border-b-0">
                    <td className="py-3 pr-3 font-medium">{inc.title}</td>
                    <td className="py-3 pr-3 font-mono-id text-xs">{inc.primary_service ?? '—'}</td>
                    <td className="py-3 pr-3">
                      <span
                        className={`inline-block rounded px-2 py-0.5 text-xs font-mono-id ${
                          inc.severity === 'critical'
                            ? 'bg-[#B54C4C]/12 text-[#8B2F2F]'
                            : 'bg-[#A86516]/12 text-[#8A510E]'
                        }`}
                      >
                        {inc.severity}
                      </span>
                    </td>
                    <td className="py-3 pr-3 font-mono-id text-xs">
                      {inc.alert_deliveries} / {inc.unique_evidence_count}
                    </td>
                    <td className="py-3 pr-3 font-mono-id text-xs">{inc.status}</td>
                    <td className="py-3 text-right">
                      <button
                        type="button"
                        disabled={!inc.latest_run_id}
                        onClick={() => onOpenIncident(inc)}
                        className="rounded-lg bg-[#087E83] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#06696D] disabled:opacity-40"
                      >
                        Investigate
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
