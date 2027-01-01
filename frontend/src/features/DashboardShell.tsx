import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, type AuthUserResponse, type IncidentSummary } from '../api/client';
import { formatRole } from '../utils/labels';
import { AuditTimelineView } from './AuditTimelineView';
import { EvaluationView } from './EvaluationView';
import { OverviewView } from './OverviewView';
import { SettingsView } from './SettingsView';
import { WorkbenchView } from './WorkbenchView';

type TabKey = 'overview' | 'workbench' | 'audit' | 'evaluation' | 'settings';

const icons: Record<TabKey, React.ReactNode> = {
  overview: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </>
  ),
  workbench: (
    <>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="m16 16 5 5M7 10.5h7M10.5 7v7" />
    </>
  ),
  audit: (
    <>
      <path d="M7 4v16M7 6h13M7 12h9M7 18h13" />
      <circle cx="4" cy="6" r=".6" />
      <circle cx="4" cy="12" r=".6" />
      <circle cx="4" cy="18" r=".6" />
    </>
  ),
  evaluation: (
    <>
      <path d="M4 20V4M4 20h16M8 16l4-7 4 3 4-7" />
      <circle cx="20" cy="5" r="1" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2" />
      <circle cx="12" cy="12" r="7" />
    </>
  ),
};

const navItems: Array<{ key: TabKey; label: string; description: string }> = [
  { key: 'overview', label: 'Overview', description: 'Incidents and data sources' },
  { key: 'workbench', label: 'Investigation', description: 'Compare possible causes' },
  { key: 'audit', label: 'Activity Log', description: 'Follow the decisions' },
  { key: 'evaluation', label: 'Benchmarks', description: 'Inspect research results' },
  { key: 'settings', label: 'Settings', description: 'Manage integrations' },
];

export function DashboardShell({
  user,
  onLogout,
}: {
  user: AuthUserResponse;
  onLogout: () => void;
}) {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>('overview');
  const [selectedIncident, setSelectedIncident] = useState<IncidentSummary | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const [expert, setExpert] = useState(false);
  const [logoutError, setLogoutError] = useState(false);

  async function handleLogout() {
    setLoggingOut(true);
    setLogoutError(false);
    try {
      await api.logout(user.csrf_token);
      await queryClient.cancelQueries({ predicate: (query) => query.queryKey[0] !== 'auth' });
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'auth' });
      onLogout();
    } catch {
      setLogoutError(true);
    } finally {
      setLoggingOut(false);
    }
  }

  function navigate(next: TabKey) {
    setTab(next);
  }

  return (
    <div className="desk-shell">
      <a href="#desk-main" className="desk-skip">
        Skip to content
      </a>
      <aside className="desk-sidebar">
        <div className="desk-brand">
          <span className="desk-mark" aria-hidden="true">
            <svg viewBox="0 0 36 36" fill="none">
              <circle cx="18" cy="18" r="13" stroke="currentColor" strokeWidth="1.5" opacity=".4" />
              <circle cx="18" cy="18" r="8" stroke="currentColor" strokeWidth="1.5" opacity=".7" />
              <path
                d="M10 18h5l3-7 3 14 3-7h3"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
          <div>
            <p className="desk-brand-name">
              echo<span>proof</span>
            </p>
            <p className="desk-brand-sub">Evidence Desk</p>
          </div>
        </div>
        <div className="desk-workspace">
          <span>Workspace</span>
          <strong>{user.workspace_name}</strong>
        </div>
        <nav aria-label="Primary navigation" className="desk-nav">
          {navItems.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => navigate(item.key)}
              aria-current={tab === item.key ? 'page' : undefined}
              aria-label={item.label}
              className={'desk-nav-item' + (tab === item.key ? ' is-active' : '')}
            >
              <svg
                viewBox="0 0 24 24"
                aria-hidden="true"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.65"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                {icons[item.key]}
              </svg>
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
        <div className="desk-sidebar-footer">
          <span className="desk-avatar" aria-hidden="true">
            {(user.display_name || user.email).slice(0, 1).toUpperCase()}
          </span>
          <div className="desk-account">
            <strong>{user.display_name || user.email}</strong>
            <span>{formatRole(user.role)}</span>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            disabled={loggingOut}
            className="desk-signout"
            aria-label="Sign out"
            title="Sign out"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
              <path d="M10 4H5v16h5M10 12h11m-4-4 4 4-4 4" />
            </svg>
          </button>
        </div>
        {logoutError && (
          <p role="alert" className="desk-sidebar-error">
            Sign-out failed. Please retry.
          </p>
        )}
      </aside>
      <div className="desk-content">
        <header className="desk-topbar">
          <div>
            <p className="desk-breadcrumb">
              {user.workspace_name} / {navItems.find((i) => i.key === tab)?.label}
            </p>
            <strong>{navItems.find((i) => i.key === tab)?.description}</strong>
          </div>
          <div className="desk-mode" role="group" aria-label="Investigation detail level">
            <button type="button" aria-pressed={!expert} onClick={() => setExpert(false)}>
              Guided
            </button>
            <button type="button" aria-pressed={expert} onClick={() => setExpert(true)}>
              Expert
            </button>
          </div>
        </header>
        <main id="desk-main" className="desk-main">
          {tab === 'overview' && (
            <OverviewView
              workspaceId={user.workspace_id}
              onOpenIncident={(inc) => {
                setSelectedIncident(inc);
                navigate('workbench');
              }}
            />
          )}
          {tab === 'workbench' &&
            (selectedIncident?.latest_run_id ? (
              <WorkbenchView
                key={selectedIncident.latest_run_id}
                user={user}
                incident={selectedIncident}
                onBack={() => navigate('overview')}
                expert={expert}
              />
            ) : (
              <div className="desk-empty">
                <h1>Start with an incident</h1>
                <p>Open an incident to compare explanations, verify evidence and choose the next check.</p>
                <button type="button" className="desk-primary" onClick={() => navigate('overview')}>
                  View incidents
                </button>
              </div>
            ))}
          {tab === 'audit' && (
            <AuditTimelineView
              key={selectedIncident?.latest_run_id ?? 'none'}
              incident={selectedIncident}
              expert={expert}
            />
          )}
          {tab === 'evaluation' && <EvaluationView />}
          {tab === 'settings' && <SettingsView user={user} />}
        </main>
      </div>
    </div>
  );
}
