import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type DecisionEventDTO, type IncidentSummary } from '../api/client';
import { formatEventTitle, formatReasonCode } from '../utils/labels';

interface AuditTimelineViewProps {
  incident: IncidentSummary | null;
  expert?: boolean;
}

export function AuditTimelineView({ incident, expert = false }: AuditTimelineViewProps) {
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
      <div className="rounded-2xl border border-dashed border-[#E1DFDA] bg-white p-10 text-center space-y-1">
        <p className="text-sm font-medium text-[#17232B]">No activity selected yet</p>
        <p className="text-xs text-[#5D6C73]">
          Open an incident from Overview to see every step ECHO-PROOF took in chronological order.
        </p>
      </div>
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
    a.download = `echoproof-activity-${runId!.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const streamLabel =
    sseStatus === 'connected'
      ? 'Live updates connected'
      : sseStatus === 'fallback'
        ? 'Auto-refreshing every 5s'
        : 'Checking stream…';

  return (
    <section className="rounded-2xl border border-[#E1DFDA] bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-[#17232B]">Activity Log</h1>
          <p className="text-xs text-[#5D6C73]">
            Step-by-step history for <strong>{incident.title}</strong> · {streamLabel}
          </p>
        </div>
        <button
          type="button"
          onClick={handleExport}
          className="rounded-lg border border-[#C9C6BE] bg-white px-3 py-1.5 text-xs font-medium hover:bg-[#F6F5F2]"
        >
          Download report (JSON)
        </button>
      </div>

      <ol className="space-y-3">
        {events.map((ev) => {
          const payload = ev.payload as Record<string, unknown>;
          const note = typeof payload.note === 'string' ? payload.note : null;
          const reasons = Array.isArray(payload.reason_codes)
            ? payload.reason_codes.map((r) => formatReasonCode(String(r)))
            : [];
          return (
            <li key={ev.sequence} className="rounded-xl border border-[#E1DFDA] p-3.5 text-xs space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[#17232B]">
                  Step {ev.sequence}: {formatEventTitle(ev.outcome)}
                </span>
                <span className="text-[#5D6C73]">
                  {new Date(ev.created_at).toLocaleString()}
                </span>
              </div>
              {note && <p className="text-[#34434B]">{note}</p>}
              {reasons.length > 0 && (
                <ul className="list-disc list-inside text-[#34434B] space-y-0.5">
                  {reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              )}
              <details open={expert || undefined} className="pt-1">
                <summary className="cursor-pointer text-[11px] text-[#5D6C73]">
                  View raw record
                </summary>
                <pre className="mt-1.5 rounded bg-[#F6F5F2] border border-[#EFECE6] p-2 overflow-x-auto font-mono-id text-[11px] text-[#34434B]">
                  {JSON.stringify(ev.payload, null, 2)}
                </pre>
              </details>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
