import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, type AuthUserResponse, type IncidentSummary } from '../api/client';
import { AuditTimelineView } from './AuditTimelineView';
import { EvaluationView } from './EvaluationView';
import { OverviewView } from './OverviewView';
import { SettingsView } from './SettingsView';
import { WorkbenchView } from './WorkbenchView';

type TabKey = 'overview' | 'workbench' | 'audit' | 'evaluation' | 'settings';

interface DashboardShellProps {
  user: AuthUserResponse;
  onLogout: () => void;
}

export function DashboardShell({ user, onLogout }: DashboardShellProps) {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>('overview');
  const [selectedIncident, setSelectedIncident] = useState<IncidentSummary | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await api.logout(user.csrf_token);
    } finally {
      queryClient.clear();
      onLogout();
      setLoggingOut(false);
    }
  }

  const navItems: Array<{ key: TabKey; label: string }> = [
    { key: 'overview', label: 'Overview' },
    { key: 'workbench', label: 'Workbench' },
    { key: 'audit', label: 'Audit' },
    { key: 'evaluation', label: 'Evaluation' },
    { key: 'settings', label: 'Settings' },
  ];

  return (
    <div className="min-h-screen bg-[#F6F5F2] text-[#17232B]">
      <header className="border-b border-[#E1DFDA] bg-white">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#087E83]/30 bg-[#087E83]/10 text-[#087E83] font-semibold text-sm">
              EP
            </span>
            <div>
              <p className="text-sm font-semibold leading-tight">ECHO-PROOF Evidence Desk</p>
              <p className="text-xs text-[#5D6C73] font-mono-id">
                {user.workspace_name} · Role: {user.role}
              </p>
            </div>
          </div>

          <nav aria-label="Primary navigation" className="flex flex-wrap items-center gap-1">
            {navItems.map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setTab(item.key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  tab === item.key
                    ? 'bg-[#087E83] text-white'
                    : 'text-[#5D6C73] hover:bg-[#F6F5F2] hover:text-[#17232B]'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-3">
            <span className="hidden md:inline text-xs text-[#5D6C73] font-mono-id">
              {user.email}
            </span>
            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              className="rounded-lg border border-[#C9C6BE] bg-white px-3 py-1.5 text-xs font-medium text-[#17232B] hover:bg-[#F6F5F2] disabled:opacity-60"
            >
              {loggingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
        {tab === 'overview' && (
          <OverviewView
            workspaceId={user.workspace_id}
            onOpenIncident={(inc) => {
              setSelectedIncident(inc);
              setTab('workbench');
            }}
          />
        )}
        {tab === 'workbench' &&
          (selectedIncident && selectedIncident.latest_run_id ? (
            <WorkbenchView
              user={user}
              incident={selectedIncident}
              onBack={() => setTab('overview')}
            />
          ) : (
            <div className="rounded-xl border border-dashed border-[#E1DFDA] bg-white p-10 text-center text-sm text-[#5D6C73]">
              Select an incident from{' '}
              <button
                type="button"
                onClick={() => setTab('overview')}
                className="text-[#087E83] underline"
              >
                Overview
              </button>{' '}
              to open its Investigation Workbench.
            </div>
          ))}
        {tab === 'audit' && <AuditTimelineView incident={selectedIncident} />}
        {tab === 'evaluation' && <EvaluationView />}
        {tab === 'settings' && <SettingsView user={user} />}
      </main>
    </div>
  );
}
