import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App } from '../src/app/App';

function renderApp() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

describe('Evidence Desk Phase 0 Auth Shell', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders login view when /api/v1/auth/me returns 401', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: 'AUTH_REQUIRED',
          message: 'Authentication required.',
          request_id: 'req-1',
          retryable: false,
        }),
        { status: 401, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    renderApp();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /^ECHO-PROOF$/i })).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Sign in/i })).toBeInTheDocument();
    expect(screen.getByText(/created by your workspace administrator/i)).toBeInTheDocument();
  });

  it('disables integration creation for VIEWER role', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/me')) {
        return new Response(
          JSON.stringify({
            user_id: 'u-1',
            email: 'viewer@test.local',
            display_name: 'Viewer',
            workspace_id: 'ws-1',
            workspace_name: 'Alpha Ops',
            role: 'VIEWER',
            csrf_token: 'csrf-123',
            available_workspaces: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });

    renderApp();
    await waitFor(() => {
      expect(screen.getByText(/Read-only Viewer/i)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'Settings' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Create integration/i })).toBeDisabled();
    });
    expect(screen.getByText(/Read-only access/i)).toBeInTheDocument();
  });

  it('shows honest not_run state in Evaluation tab when no artifact exists', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/me')) {
        return new Response(
          JSON.stringify({
            user_id: 'u-1',
            email: 'admin@test.local',
            display_name: 'Admin',
            workspace_id: 'ws-1',
            workspace_name: 'Alpha Ops',
            role: 'ADMIN',
            csrf_token: 'csrf-123',
            available_workspaces: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/evaluation/runs')) {
        return new Response(JSON.stringify({ status: 'not_run', runs: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });

    renderApp();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Benchmarks' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Benchmarks' }));
    await waitFor(() => {
      expect(screen.getByText(/No computed evaluation artifact found/i)).toBeInTheDocument();
    });
  });
});
