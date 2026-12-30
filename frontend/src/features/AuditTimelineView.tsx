import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type IncidentSummary } from '../api/client';
import type { DecisionEventDTO } from '../api/client';

interface AuditTimelineViewProps {
  incident: IncidentSummary | null;
}

export function AuditTimelineView({ incident }: AuditTimelineViewProps) {
  const runId = incident?.latest_run_id ?? null;
  const [sseStatus, setSseStatus] = useState<'idle' | 'connected' | 'fallback'>('idle');
  const [liveEvents, setLiveEvents] = useState<DecisionEventDTO[]>([]);

  const eventsQ = useQuery({
    queryKey: ['audit-events', runId],
    queryFn: () => (runId ? api.pollEvents(runId, 0) : Promise.resolve([])),
    enabled: Boolean(runId),
    refetchInterval: sseStatus === 'fallback' ? 5000 : false,
  });

  useEffect(() => {
    if (!runId || typeof EventSource === 'undefined') return;
    setSseStatus('idle');
    const es = new EventSource(`/api/v1/investigations/${runId}/events?after_sequence=0`);
    es.onopen = () => setSseStatus('connected');
    es.addEventListener('decision_event', (msg) => {
      try {
        const parsed = JSON.parse((msg as MessageEvent).data) as DecisionEventDTO;
        setLiveEvents((prev) =>
          prev.some((e) => e.sequence === parsed.sequence) ? prev : [...prev, parsed],
        );
      } catch {
        // ignore malformed frame
      }
    });
    es.onerror = () => {
      setSseStatus('fallback');
      es.close();
    };
    return () => {
      es.close();
    };
  }, [runId]);

  if (!incident || !runId) {
    return (
      <p className="text-sm text-[#5D6C73] rounded-xl border border-dashed border-[#E1DFDA] bg-white p-10 text-center">
        Select an incident from Overview to inspect its monotonic audit timeline.
      </p>
    );
  }

  const mergedMap = new Map<number, DecisionEventDTO>();
  for (const e of eventsQ.data ?? []) mergedMap.set(e.sequence, e);
  for (const e of liveEvents) mergedMap.set(e.sequence, e);
  const events = Array.from(mergedMap.values()).sort((a, b) => a.sequence - b.sequence);

  function handleExport() {
    const blob = new Blob([JSON.stringify({ incident_id: incident!.id, run_id: runId, events }, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `echoproof-audit-${runId!.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="rounded-xl border border-[#E1DFDA] bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">Monotonic Audit Timeline</h2>
          <p className="text-xs text-[#5D6C73] font-mono-id">
            run={runId.slice(0, 8)}… · stream={sseStatus}
          </p>
        </div>
        <button
          type="button"
          onClick={handleExport}
          className="rounded-lg border border-[#C9C6BE] bg-white px-3 py-1.5 text-xs font-medium hover:bg-[#F6F5F2]"
        >
          Export scoped JSON
        </button>
      </div>

      <ol className="space-y-2.5">
        {events.map((ev) => (
          <li key={ev.sequence} className="rounded-lg border border-[#E1DFDA] p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
              <span className="font-mono-id font-semibold text-[#087E83]">
                #{ev.sequence} · {ev.outcome}
              </span>
              <span className="font-mono-id text-[#5D6C73]">{ev.created_at}</span>
            </div>
            <pre className="rounded bg-[#F6F5F2] border border-[#EFECE6] p-2 overflow-x-auto font-mono-id text-[11px] text-[#34434B]">
              {JSON.stringify(ev.payload, null, 2)}
            </pre>
          </li>
        ))}
      </ol>
    </section>
  );
}
