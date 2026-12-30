import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ApiClientError,
  api,
  type AuthUserResponse,
  type IntegrationCreateResponse,
} from '../api/client';

interface SettingsViewProps {
  user: AuthUserResponse;
}

export function SettingsView({ user }: SettingsViewProps) {
  const queryClient = useQueryClient();
  const isAdmin = user.role === 'ADMIN';

  const [name, setName] = useState('');
  const [type, setType] = useState<'ALERTMANAGER' | 'PROMETHEUS' | 'LOKI' | 'JAEGER' | 'TOPOLOGY'>('PROMETHEUS');
  const [baseUrl, setBaseUrl] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [createdNotice, setCreatedNotice] = useState<IntegrationCreateResponse | null>(null);
  const [creating, setCreating] = useState(false);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);

  const integrationsQuery = useQuery({
    queryKey: ['integrations', user.workspace_id],
    queryFn: () => api.listIntegrations(),
  });

  async function handleCreate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!isAdmin) return;
    setFormError(null);
    setCreatedNotice(null);
    setCreating(true);
    try {
      const created = await api.createIntegration(
        { name: name.trim(), integration_type: type, base_url: baseUrl.trim() || null },
        user.csrf_token,
      );
      setCreatedNotice(created);
      setName('');
      setBaseUrl('');
      await queryClient.invalidateQueries({ queryKey: ['integrations', user.workspace_id] });
    } catch (err) {
      setFormError(err instanceof ApiClientError ? `${err.message} (${err.code})` : 'Failed to create integration.');
    } finally {
      setCreating(false);
    }
  }

  async function handleVerify(id: string) {
    if (!isAdmin) return;
    setVerifyingId(id);
    setFormError(null);
    try {
      await api.verifyIntegration(id, user.csrf_token);
      await queryClient.invalidateQueries({ queryKey: ['integrations', user.workspace_id] });
    } catch (err) {
      setFormError(err instanceof ApiClientError ? err.message : 'Verification failed.');
    } finally {
      setVerifyingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="lg:col-span-2 rounded-xl border border-[#E1DFDA] bg-white p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Workspace Integrations</h2>
            <span className="text-xs font-mono-id text-[#5D6C73]">Secrets masked · SSRF allowlisted</span>
          </div>

          {integrationsQuery.isLoading && <p className="text-sm text-[#5D6C73]">Loading…</p>}
          {integrationsQuery.data && integrationsQuery.data.items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[#E1DFDA] text-[#5D6C73]">
                    <th className="py-2 pr-3">Name</th>
                    <th className="py-2 pr-3">Type</th>
                    <th className="py-2 pr-3">Endpoint</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 text-right">Check</th>
                  </tr>
                </thead>
                <tbody>
                  {integrationsQuery.data.items.map((item) => (
                    <tr key={item.id} className="border-b border-[#EFECE6] last:border-b-0">
                      <td className="py-2.5 pr-3 font-medium text-[#17232B]">{item.name}</td>
                      <td className="py-2.5 pr-3 font-mono-id">{item.integration_type}</td>
                      <td className="py-2.5 pr-3 font-mono-id text-[#5D6C73]">{item.base_url ?? '—'}</td>
                      <td className="py-2.5 pr-3 font-mono-id">
                        <span className={item.health_status === 'HEALTHY' ? 'text-[#087E83]' : 'text-[#8A510E]'}>
                          {item.health_status}
                        </span>
                      </td>
                      <td className="py-2.5 text-right">
                        <button
                          type="button"
                          disabled={!isAdmin || verifyingId === item.id}
                          onClick={() => handleVerify(item.id)}
                          className="rounded border border-[#C9C6BE] px-2 py-1 hover:bg-[#F6F5F2] disabled:opacity-40"
                        >
                          {verifyingId === item.id ? 'Checking…' : 'Verify'}
                        </button>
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
              ? 'Outbound URLs are validated against server SSRF host/port allowlists.'
              : 'Read-only access: only ADMIN members can mutate workspace integrations.'}
          </p>
          {formError && (
            <div role="alert" className="mb-3 rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 px-3 py-2 text-xs text-[#8B2F2F]">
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
          <form onSubmit={handleCreate} className="space-y-3">
            <input
              type="text"
              required
              disabled={!isAdmin || creating}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Integration name"
              className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm disabled:bg-[#F6F5F2]"
            />
            <select
              disabled={!isAdmin || creating}
              value={type}
              onChange={(e) => setType(e.target.value as typeof type)}
              className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm bg-white disabled:bg-[#F6F5F2]"
            >
              <option value="PROMETHEUS">PROMETHEUS</option>
              <option value="ALERTMANAGER">ALERTMANAGER</option>
              <option value="LOKI">LOKI</option>
              <option value="JAEGER">JAEGER</option>
              <option value="TOPOLOGY">TOPOLOGY</option>
            </select>
            <input
              type="url"
              disabled={!isAdmin || creating}
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="http://prometheus:9090"
              className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm font-mono-id disabled:bg-[#F6F5F2]"
            />
            <button
              type="submit"
              disabled={!isAdmin || creating}
              className="w-full rounded-lg bg-[#087E83] px-3 py-2 text-sm font-medium text-white hover:bg-[#06696D] disabled:opacity-50"
            >
              {creating ? 'Saving…' : 'Create integration'}
            </button>
          </form>
        </section>
      </div>

      <section className="rounded-xl border border-[#E1DFDA] bg-white p-5 space-y-2 text-xs text-[#34434B]">
        <h3 className="text-sm font-semibold text-[#17232B]">Isolated Lab Boundary</h3>
        <p>
          Fault injection and hidden ground-truth reveals run solely inside the isolated{' '}
          <code className="font-mono-id">lab-controller</code> service (loopback{' '}
          <code className="font-mono-id">127.0.0.1:18090</code>, protected by{' '}
          <code className="font-mono-id">LAB_CONTROLLER_TOKEN</code>). Investigator views never receive
          ground-truth labels.
        </p>
        <h3 className="text-sm font-semibold text-[#17232B] pt-2">Alertmanager Webhook Setup</h3>
        <pre className="rounded-lg bg-[#F6F5F2] border border-[#EFECE6] p-3 overflow-x-auto font-mono-id">
{`POST /api/v1/webhooks/alertmanager/<integration_id>
Authorization: Bearer <one-time epw_ token>
Content-Type: application/json`}
        </pre>
      </section>
    </div>
  );
}
