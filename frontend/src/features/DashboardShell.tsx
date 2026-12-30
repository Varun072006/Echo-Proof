import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ApiClientError,
  api,
  type AuthUserResponse,
  type IntegrationCreateResponse,
} from '../api/client';

interface DashboardShellProps {
  user: AuthUserResponse;
  onLogout: () => void;
}

export function DashboardShell({ user, onLogout }: DashboardShellProps) {
  const queryClient = useQueryClient();
  const isAdmin = user.role === 'ADMIN';

  const [loggingOut, setLoggingOut] = useState(false);
  const [name, setName] = useState('');
  const [type, setType] = useState<'ALERTMANAGER' | 'PROMETHEUS' | 'LOKI' | 'JAEGER' | 'TOPOLOGY'>(
    'PROMETHEUS',
  );
  const [baseUrl, setBaseUrl] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [createdNotice, setCreatedNotice] = useState<IntegrationCreateResponse | null>(null);
  const [creating, setCreating] = useState(false);

  const integrationsQuery = useQuery({
    queryKey: ['integrations', user.workspace_id],
    queryFn: () => api.listIntegrations(),
  });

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

  async function handleCreateIntegration(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!isAdmin) return;
    setFormError(null);
    setCreatedNotice(null);
    setCreating(true);
    try {
      const created = await api.createIntegration(
        {
          name: name.trim(),
          integration_type: type,
          base_url: baseUrl.trim() || null,
        },
        user.csrf_token,
      );
      setCreatedNotice(created);
      setName('');
      setBaseUrl('');
      await queryClient.invalidateQueries({ queryKey: ['integrations', user.workspace_id] });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setFormError(`${err.message} (${err.code})`);
      } else {
        setFormError('Failed to create integration.');
      }
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#F6F5F2] text-[#17232B]">
      <header className="border-b border-[#E1DFDA] bg-white">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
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

          <div className="flex items-center gap-3">
            <span className="hidden sm:inline text-xs text-[#5D6C73] font-mono-id">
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

      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-6">
        <section
          aria-label="Phase status"
          className="rounded-xl border border-[#A86516]/35 bg-[#FFFBF4] px-5 py-4"
        >
          <p className="text-xs font-mono-id uppercase tracking-wide text-[#8A510E] mb-1">
            Honest Status · Phase 0 Scaffold
          </p>
          <p className="text-sm text-[#17232B]">
            Authentication, CSRF, RBAC, and workspace-scoped integration persistence are live.
            Monitoring ingestion (Phase 1), reasoning/lineage scoring (Phase 2), RL policy training
            (Phase 3), and full incident workbench (Phase 4) are{' '}
            <strong>not connected yet</strong> — zero fabricated alerts or benchmarks are displayed.
          </p>
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <section className="lg:col-span-2 rounded-xl border border-[#E1DFDA] bg-white p-5">
            <div className="flex items-center justify-between gap-2 mb-4">
              <h2 className="text-base font-semibold">Workspace Integrations</h2>
              <span className="text-xs font-mono-id text-[#5D6C73]">Secrets masked</span>
            </div>

            {integrationsQuery.isLoading && (
              <p className="text-sm text-[#5D6C73]">Loading integrations…</p>
            )}

            {integrationsQuery.isError && (
              <div
                role="alert"
                className="rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 px-3 py-2 text-sm text-[#8B2F2F]"
              >
                Unable to load integrations.{' '}
                <button
                  type="button"
                  onClick={() => integrationsQuery.refetch()}
                  className="underline font-medium"
                >
                  Retry
                </button>
              </div>
            )}

            {integrationsQuery.data && integrationsQuery.data.items.length === 0 && (
              <p className="text-sm text-[#5D6C73] py-6 text-center border border-dashed border-[#E1DFDA] rounded-lg">
                No integrations configured in this workspace yet.
              </p>
            )}

            {integrationsQuery.data && integrationsQuery.data.items.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-[#E1DFDA] text-xs text-[#5D6C73]">
                      <th className="py-2 pr-3 font-medium">Name</th>
                      <th className="py-2 pr-3 font-medium">Type</th>
                      <th className="py-2 pr-3 font-medium">Endpoint</th>
                      <th className="py-2 pr-3 font-medium">Secret</th>
                      <th className="py-2 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {integrationsQuery.data.items.map((item) => (
                      <tr key={item.id} className="border-b border-[#EFECE6] last:border-b-0">
                        <td className="py-2.5 pr-3 font-medium">{item.name}</td>
                        <td className="py-2.5 pr-3 font-mono-id text-xs">
                          {item.integration_type}
                        </td>
                        <td className="py-2.5 pr-3 font-mono-id text-xs text-[#5D6C73]">
                          {item.base_url ?? '—'}
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          {item.secret_configured
                            ? 'Encrypted'
                            : item.webhook_token_prefix
                              ? `${item.webhook_token_prefix}…`
                              : 'None'}
                        </td>
                        <td className="py-2.5 font-mono-id text-xs text-[#8A510E]">
                          {item.health_status}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-xl border border-[#E1DFDA] bg-white p-5">
            <h2 className="text-base font-semibold mb-1">Add Integration</h2>
            <p className="text-xs text-[#5D6C73] mb-4">
              {isAdmin
                ? 'Hosts and ports are validated against server SSRF allowlists.'
                : 'Read-only access: only ADMIN members can mutate workspace integrations.'}
            </p>

            {formError && (
              <div
                role="alert"
                className="mb-3 rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 px-3 py-2 text-xs text-[#8B2F2F]"
              >
                {formError}
              </div>
            )}

            {createdNotice && (
              <div className="mb-3 rounded-lg border border-[#087E83]/40 bg-[#087E83]/8 px-3 py-2 text-xs text-[#065F63] space-y-1">
                <p className="font-medium">Created {createdNotice.name}.</p>
                {createdNotice.webhook_bearer_token && (
                  <p className="font-mono-id break-all">
                    One-time webhook token: {createdNotice.webhook_bearer_token}
                  </p>
                )}
              </div>
            )}

            <form onSubmit={handleCreateIntegration} className="space-y-3">
              <div>
                <label htmlFor="int-name" className="block text-xs font-medium mb-1">
                  Name
                </label>
                <input
                  id="int-name"
                  type="text"
                  required
                  disabled={!isAdmin || creating}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Lab Prometheus"
                  className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm disabled:bg-[#F6F5F2] disabled:text-[#5D6C73]"
                />
              </div>

              <div>
                <label htmlFor="int-type" className="block text-xs font-medium mb-1">
                  Type
                </label>
                <select
                  id="int-type"
                  disabled={!isAdmin || creating}
                  value={type}
                  onChange={(e) => setType(e.target.value as typeof type)}
                  className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm bg-white disabled:bg-[#F6F5F2] disabled:text-[#5D6C73]"
                >
                  <option value="PROMETHEUS">PROMETHEUS</option>
                  <option value="ALERTMANAGER">ALERTMANAGER</option>
                  <option value="LOKI">LOKI</option>
                  <option value="JAEGER">JAEGER</option>
                  <option value="TOPOLOGY">TOPOLOGY</option>
                </select>
              </div>

              <div>
                <label htmlFor="int-url" className="block text-xs font-medium mb-1">
                  Base URL (allowlisted)
                </label>
                <input
                  id="int-url"
                  type="url"
                  disabled={!isAdmin || creating}
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="http://prometheus:9090"
                  className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm font-mono-id disabled:bg-[#F6F5F2] disabled:text-[#5D6C73]"
                />
              </div>

              <button
                type="submit"
                disabled={!isAdmin || creating}
                className="w-full rounded-lg bg-[#087E83] px-3 py-2 text-sm font-medium text-white hover:bg-[#06696D] disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {creating ? 'Saving…' : 'Create integration'}
              </button>
            </form>
          </section>
        </div>
      </main>
    </div>
  );
}
