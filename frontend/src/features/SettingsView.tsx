import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ApiClientError,
  api,
  type AuthUserResponse,
  type IntegrationCreateResponse,
} from '../api/client';
import { formatHealthStatus, formatProvider } from '../utils/labels';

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
      setFormError(err instanceof ApiClientError ? err.message : 'Failed to add data source.');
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
      setFormError(err instanceof ApiClientError ? err.message : 'Connection check failed.');
    } finally {
      setVerifyingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="lg:col-span-2 rounded-2xl border border-[#dce2da] bg-white p-5 space-y-4">
          <div>
            <h1 className="text-lg font-semibold text-[#19362d]">Connected Data Sources</h1>
            <p className="text-xs text-[#5d7166]">
              ECHO-PROOF only reads telemetry — it never restarts or modifies your services.
            </p>
          </div>

          {integrationsQuery.isLoading && <p className="text-sm text-[#5D6C73]">Loading…</p>}
          {integrationsQuery.data && integrationsQuery.data.items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[#E1DFDA] text-[#5D6C73]">
                    <th className="py-2 pr-3 font-medium">Name</th>
                    <th className="py-2 pr-3 font-medium">Source Type</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {integrationsQuery.data.items.map((item) => {
                    const hs = formatHealthStatus(item.health_status);
                    return (
                      <tr key={item.id} className="border-b border-[#EFECE6] last:border-b-0">
                        <td className="py-3 pr-3 font-medium text-[#17232B]">{item.name}</td>
                        <td className="py-3 pr-3 text-[#34434B]">
                          {formatProvider(item.integration_type)}
                        </td>
                        <td className="py-3 pr-3">
                          <span
                            className={`inline-block rounded-full px-2.5 py-0.5 font-medium ${
                              hs.ok ? 'bg-[#17685b]/12 text-[#173a31]' : 'bg-[#A86516]/12 text-[#8A510E]'
                            }`}
                          >
                            {hs.label}
                          </span>
                        </td>
                        <td className="py-3 text-right">
                          <button
                            type="button"
                            disabled={!isAdmin || verifyingId === item.id}
                            onClick={() => handleVerify(item.id)}
                            className="rounded-lg border border-[#C9C6BE] px-2.5 py-1 hover:bg-[#F6F5F2] disabled:opacity-40"
                          >
                            {verifyingId === item.id ? 'Checking…' : 'Test connection'}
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

        <section className="rounded-2xl border border-[#dce2da] bg-white p-5">
          <h2 className="text-base font-semibold text-[#19362d] mb-1">Add Data Source</h2>
          <p className="text-xs text-[#5D6C73] mb-4">
            {isAdmin
              ? 'Only approved internal hosts and ports are allowed for security.'
              : 'Read-only access: only workspace Admins can add or change connections.'}
          </p>
          {formError && (
            <div role="alert" className="mb-3 rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 px-3 py-2 text-xs text-[#8B2F2F]">
              {formError}
            </div>
          )}
          {createdNotice && (
            <div className="mb-3 rounded-lg border border-[#087E83]/40 bg-[#087E83]/8 px-3 py-2 text-xs text-[#065F63] space-y-1">
              <p className="font-medium">Added {createdNotice.name}.</p>
              {createdNotice.webhook_bearer_token && (
                <p className="font-mono-id break-all">
                  Save this token now (shown once): {createdNotice.webhook_bearer_token}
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
              placeholder="e.g. Lab Metrics"
              className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm disabled:bg-[#F6F5F2]"
            />
            <select
              disabled={!isAdmin || creating}
              value={type}
              onChange={(e) => setType(e.target.value as typeof type)}
              className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm bg-white disabled:bg-[#F6F5F2]"
            >
              <option value="PROMETHEUS">Metrics (Prometheus)</option>
              <option value="ALERTMANAGER">Alerts (Alertmanager)</option>
              <option value="LOKI">Logs (Loki)</option>
              <option value="JAEGER">Traces (Jaeger)</option>
              <option value="TOPOLOGY">Service Map</option>
            </select>
            <input
              type="url"
              disabled={!isAdmin || creating}
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="http://prometheus:9090"
              className="w-full rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-sm disabled:bg-[#F6F5F2]"
            />
            <button
              type="submit"
              disabled={!isAdmin || creating}
              className="w-full rounded-lg bg-[#17685b] px-3 py-2 text-sm font-medium text-white hover:bg-[#125449] disabled:opacity-50"
            >
              {creating ? 'Adding…' : 'Create integration'}
            </button>
          </form>
        </section>
      </div>

      <details className="rounded-2xl border border-[#dce2da] bg-white p-5 text-xs text-[#34434B]">
        <summary className="text-sm font-semibold text-[#17232B] cursor-pointer">
          Advanced: Webhook & Sandbox Security Details
        </summary>
        <div className="mt-3 space-y-2">
          <p>
            Synthetic test faults run inside an isolated lab controller (loopback{' '}
            <code className="font-mono-id">127.0.0.1:18090</code>) with hidden ground truth so
            investigators never see the answer in advance.
          </p>
          <p>
            Workspace accounts are provisioned by administrators only (no public self-signup).
            Stored secrets are encrypted at the application layer and never displayed after creation.
          </p>
          <pre className="rounded-lg bg-[#F6F5F2] border border-[#EFECE6] p-3 overflow-x-auto font-mono-id">
{`POST /api/v1/webhooks/alertmanager/<integration_id>
Authorization: Bearer <one-time epw_ token>
Content-Type: application/json`}
          </pre>
        </div>
      </details>
    </div>
  );
}
