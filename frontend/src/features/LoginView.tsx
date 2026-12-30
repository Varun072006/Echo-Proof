import { useState } from 'react';
import { ApiClientError, api, type AuthUserResponse } from '../api/client';

interface LoginViewProps {
  onSuccess: (user: AuthUserResponse) => void;
}

export function LoginView({ onSuccess }: LoginViewProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErrorMessage(null);
    setSubmitting(true);
    try {
      const user = await api.login(email.trim(), password);
      setPassword('');
      onSuccess(user);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMessage(`${err.message} (${err.code})`);
      } else {
        setErrorMessage('Unable to reach the authentication service.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="min-h-screen flex items-center justify-center px-4 py-10 bg-[#F6F5F2]">
      <div className="w-full max-w-md bg-white border border-[#E1DFDA] rounded-xl p-8 shadow-sm">
        <div className="flex items-center gap-3 mb-6">
          <div
            className="w-9 h-9 rounded-lg border border-[#087E83]/30 bg-[#087E83]/10 flex items-center justify-center shrink-0"
            aria-hidden="true"
          >
            <svg viewBox="0 0 24 24" className="w-5 h-5 text-[#087E83]" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="9" />
              <path d="M8 12l3 3 5-6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-[#17232B]">
              ECHO-PROOF DIAGNOSIS
            </h1>
            <p className="text-xs text-[#5D6C73] font-mono-id">
              Evidence Desk · Phase 0 Auth Shell
            </p>
          </div>
        </div>

        <p className="text-sm text-[#5D6C73] mb-6 leading-relaxed">
          Sign in with your administrator-provisioned account. Sessions use HttpOnly cookies with
          server-verified CSRF and workspace scoping.
        </p>

        {errorMessage && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-[#B54C4C]/40 bg-[#B54C4C]/8 px-3 py-2.5 text-sm text-[#8B2F2F]"
          >
            {errorMessage}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="email" className="block text-sm font-medium text-[#17232B] mb-1">
              Email
            </label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-[#C9C6BE] bg-white px-3 py-2 text-sm text-[#17232B] focus:border-[#087E83]"
              placeholder="operator@echoproof.local"
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-medium text-[#17232B] mb-1">
              Password
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-[#C9C6BE] bg-white px-3 py-2 text-sm text-[#17232B] focus:border-[#087E83]"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-[#087E83] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#06696D] disabled:opacity-60 disabled:cursor-not-allowed transition-colors"
          >
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <div className="mt-6 pt-4 border-t border-[#E1DFDA] flex items-center justify-between text-xs text-[#5D6C73]">
          <span className="font-mono-id">PID TG0921555</span>
          <span>No bundled passwords</span>
        </div>
      </div>
    </main>
  );
}
