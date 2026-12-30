import type { components } from './schema';

export type AuthUserResponse = components['schemas']['AuthUserResponse'];
export type IntegrationResponse = components['schemas']['IntegrationResponse'];
export type IntegrationCreateRequest = components['schemas']['IntegrationCreateRequest'];
export type IntegrationCreateResponse = components['schemas']['IntegrationCreateResponse'];
export type PaginatedIntegrations = components['schemas']['PaginatedIntegrations'];
export type ErrorEnvelope = components['schemas']['ErrorEnvelope'];

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string;
  readonly retryable: boolean;

  constructor(status: number, envelope: ErrorEnvelope) {
    super(envelope.message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = envelope.code;
    this.requestId = envelope.request_id;
    this.retryable = envelope.retryable;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit & { csrfToken?: string | null } = {},
): Promise<T> {
  const { csrfToken, headers: rawHeaders, ...rest } = options;
  const headers = new Headers(rawHeaders);
  if (rest.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (csrfToken) {
    headers.set('X-CSRF-Token', csrfToken);
  }

  const res = await fetch(path, {
    ...rest,
    headers,
    credentials: 'same-origin',
  });

  if (!res.ok) {
    let envelope: ErrorEnvelope = {
      code: 'HTTP_ERROR',
      message: `Request failed with status ${res.status}.`,
      request_id: res.headers.get('X-Request-ID') ?? 'unknown',
      retryable: res.status === 429 || res.status === 503,
    };
    try {
      const parsed = (await res.json()) as Partial<ErrorEnvelope>;
      if (parsed.code && parsed.message) {
        envelope = {
          code: parsed.code,
          message: parsed.message,
          request_id: parsed.request_id ?? envelope.request_id,
          retryable: Boolean(parsed.retryable),
        };
      }
    } catch {
      // Non-JSON error response; keep safe fallback envelope.
    }
    throw new ApiClientError(res.status, envelope);
  }

  return (await res.json()) as T;
}

export const api = {
  getMe: () => requestJson<AuthUserResponse>('/api/v1/auth/me'),
  login: (email: string, password: string) =>
    requestJson<AuthUserResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  logout: (csrfToken: string) =>
    requestJson<{ status: string }>('/api/v1/auth/logout', {
      method: 'POST',
      csrfToken,
    }),
  listIntegrations: () => requestJson<PaginatedIntegrations>('/api/v1/integrations?limit=50'),
  createIntegration: (payload: IntegrationCreateRequest, csrfToken: string) =>
    requestJson<IntegrationCreateResponse>('/api/v1/integrations', {
      method: 'POST',
      body: JSON.stringify(payload),
      csrfToken,
    }),
};
