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
  const [searchQuery, setSearchQuery] = useState<string>('');

  const incidentsQuery = useQuery({
    queryKey: ['incidents', workspaceId, statusFilter],
    queryFn: () => api.listIncidents(statusFilter || undefined),
    refetchInterval: 15000,
  });
  const integrationsQuery = useQuery({
    queryKey: ['integrations', workspaceId],
    queryFn: () => api.listIntegrations(),
  });

  const allIncidents = incidentsQuery.data?.items ?? [];
  const trimmedSearch = searchQuery.trim().toLowerCase();
  const incidents = trimmedSearch
    ? allIncidents.filter(
        (i) =>
          i.title.toLowerCase().includes(trimmedSearch) ||
          (i.primary_service ?? '').toLowerCase().includes(trimmedSearch),
      )
    : allIncidents;
  const integrations = integrationsQuery.data?.items ?? [];
  const healthyCount = integrations.filter((i) => i.health_status === 'HEALTHY').length;
  const totalEvidence = incidents.reduce((sum, i) => sum + i.unique_evidence_count, 0);

  return (
    <div className="space-y-6">
      <section className="desk-intro">
        <div>
          <h1>Incident overview</h1>
          <p>
            See what needs attention, follow the evidence, and decide what to check before drawing a
            conclusion.
          </p>
        </div>
        <details>
          <summary>How does an investigation work?</summary>
          <ol>
            <li>Receive a monitoring alert.</li>
            <li>Compare independent observations against possible causes.</li>
            <li>Recommend a check or explain why a conclusion is possible.</li>
          </ol>
        </details>
      </section>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-xl border border-[#dce2da] bg-white p-4">
          <p className="text-xs font-medium text-[#5d7166]">Incidents in this view</p>
          <p className="text-2xl font-semibold mt-1 text-[#19362d]">
            {incidentsQuery.isSuccess ? incidents.length : '—'}
          </p>
          <p className="text-xs text-[#64746d] mt-0.5">Grouped from monitoring alerts</p>
        </div>
        <div className="rounded-xl border border-[#dce2da] bg-white p-4">
          <p className="text-xs font-medium text-[#5d7166]">Evidence records in view</p>
          <p className="text-2xl font-semibold mt-1 text-[#17685b]">
            {incidentsQuery.isSuccess ? totalEvidence : '—'}
          </p>
          <p className="text-xs text-[#64746d] mt-0.5">
            Stored records; inspect the lineage map for independence
          </p>
        </div>
        <div className="rounded-xl border border-[#dce2da] bg-white p-4">
          <p className="text-xs font-medium text-[#5d7166]">Data Sources Connected</p>
          <p className="text-2xl font-semibold mt-1 text-[#19362d]">
            {integrationsQuery.isSuccess ? `${healthyCount} / ${integrations.length}` : '—'}
          </p>
          <p className="text-xs text-[#64746d] mt-0.5">Metrics, logs, traces &amp; alerts</p>
        </div>
      </div>

      <section className="rounded-2xl border border-[#dce2da] bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-base font-semibold text-[#19362d]">Recent Incidents</h2>
            <p className="text-xs text-[#5d7166]">
              Open any incident to see possible causes, supporting proof, and recommended next steps.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor="incident-search">
              Search incidents
            </label>
            <input
              id="incident-search"
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search title or service…"
              className="rounded-lg border border-[#c9d2ca] bg-white px-2.5 py-1.5 text-xs text-[#17232B] placeholder:text-[#7c8c84]"
            />
            <label className="flex items-center gap-2 text-xs text-[#5d7166]">
              <span>Show</span>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-[#c9d2ca] bg-white px-2.5 py-1.5 text-xs text-[#17232B]"
              >
                <option value="">All incidents</option>
                <option value="OPEN">Needs Review</option>
                <option value="ALERT_RESOLVED">Alert Cleared</option>
              </select>
            </label>
          </div>
        </div>

        {incidentsQuery.isLoading && (
          <p role="status" className="text-sm text-[#5d7166] py-6">
            Loading incidents…
          </p>
        )}

        {incidentsQuery.isError && (
          <div
            role="alert"
            className="rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 p-3 text-sm text-[#8B2F2F]"
          >
            Could not load incidents right now.{' '}
            <button
              type="button"
              onClick={() => incidentsQuery.refetch()}
              className="underline font-medium"
            >
              Try again
            </button>
          </div>
        )}

        {incidentsQuery.data && incidents.length === 0 && (
          <div className="py-10 text-center border border-dashed border-[#d9e1d8] rounded-xl space-y-1">
            <p className="text-sm font-medium text-[#19362d]">No incidents match this view</p>
            <p className="text-xs text-[#5d7166]">
              {trimmedSearch
                ? 'Try clearing your search filter to see all incidents.'
                : 'New alerts will appear as the list refreshes. Check integrations if an expected incident is missing.'}
            </p>
          </div>
        )}

        {incidents.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#dce2da] text-xs text-[#5d7166]">
                  <th className="py-2 pr-3 font-medium">Incident</th>
                  <th className="py-2 pr-3 font-medium">Service</th>
                  <th className="py-2 pr-3 font-medium">Urgency</th>
                  <th className="py-2 pr-3 font-medium">Evidence records</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => {
                  const st = formatIncidentStatus(inc.status);
                  return (
                    <tr key={inc.id} className="border-b border-[#eef1ec] last:border-b-0">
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
                        <span className="font-semibold text-[#17685b]">
                          {inc.unique_evidence_count}
                        </span>{' '}
                        unique
                        <span className="text-[#64746d]">
                          {' '}
                          ({inc.alert_deliveries} alert{inc.alert_deliveries === 1 ? '' : 's'})
                        </span>
                      </td>
                      <td className="py-3.5 pr-3">
                        <span
                          className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${
                            st.tone === 'open'
                              ? 'bg-[#A86516]/12 text-[#8A510E]'
                              : 'bg-[#e6ebe4] text-[#34434B]'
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
                          className="rounded-lg bg-[#17685b] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#125449] disabled:opacity-40"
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
