import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiClientError, api, type AuthUserResponse } from '../api/client';
import { DashboardShell } from '../features/DashboardShell';
import { LoginView } from '../features/LoginView';

export function App() {
  const queryClient = useQueryClient();

  const meQuery = useQuery<AuthUserResponse | null>({
    queryKey: ['auth', 'me'],
    queryFn: async () => {
      try {
        return await api.getMe();
      } catch (err) {
        if (err instanceof ApiClientError && err.status === 401) {
          return null;
        }
        throw err;
      }
    },
  });

  if (meQuery.isLoading) {
    return (
      <main className="min-h-screen flex items-center justify-center bg-[#F6F5F2] text-sm text-[#5D6C73]">
        Checking session…
      </main>
    );
  }

  if (meQuery.isError) {
    return (
      <main className="min-h-screen flex items-center justify-center bg-[#F6F5F2] px-4">
        <div
          role="alert"
          className="max-w-md rounded-xl border border-[#B54C4C]/40 bg-white p-6 text-sm space-y-3"
        >
          <p className="font-semibold text-[#8B2F2F]">Backend unreachable</p>
          <p className="text-[#5D6C73]">
            Unable to verify session against the API server. Ensure the backend service is running.
          </p>
          <button
            type="button"
            onClick={() => meQuery.refetch()}
            className="rounded-lg border border-[#C9C6BE] px-3 py-1.5 text-xs font-medium hover:bg-[#F6F5F2]"
          >
            Retry
          </button>
        </div>
      </main>
    );
  }

  if (!meQuery.data) {
    return (
      <LoginView
        onSuccess={(user) => {
          queryClient.setQueryData(['auth', 'me'], user);
        }}
      />
    );
  }

  return (
    <DashboardShell
      user={meQuery.data}
      onLogout={() => {
        queryClient.setQueryData(['auth', 'me'], null);
      }}
    />
  );
}
