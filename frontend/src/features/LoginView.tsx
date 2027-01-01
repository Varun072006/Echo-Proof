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
        setErrorMessage(err.message);
      } else {
        setErrorMessage('Unable to reach the server. Check that ECHO-PROOF is running.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="min-h-screen flex items-center justify-center px-4 py-10 bg-[#f4f5f1]">
      <div className="w-full max-w-md bg-white border border-[#dce2da] rounded-2xl p-8 shadow-sm">
        <div className="flex items-center gap-3 mb-5">
          <div
            className="w-10 h-10 rounded-xl bg-[#142b2d] flex items-center justify-center shrink-0"
            aria-hidden="true"
          >
            <svg viewBox="0 0 36 36" className="w-6 h-6 text-[#b9e8d3]" fill="none">
              <circle cx="18" cy="18" r="13" stroke="currentColor" strokeWidth="1.8" opacity=".4" />
              <circle cx="18" cy="18" r="8" stroke="currentColor" strokeWidth="1.8" opacity=".7" />
              <path
                d="M10 18h5l3-7 3 14 3-7h3"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-[#19362d]">
              ECHO-PROOF
            </h1>
            <p className="text-xs text-[#5d7166]">Evidence Desk · Incident Diagnosis</p>
          </div>
        </div>

        <p className="text-sm text-[#34434B] mb-6 leading-relaxed">
          Understand why a service failed using real metrics, logs, and traces — without getting
          fooled by repeated alerts or guesswork.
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
              placeholder="admin@echoproof.local"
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
            className="w-full rounded-lg bg-[#17685b] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#125449] disabled:opacity-60 disabled:cursor-not-allowed transition-colors"
          >
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <p className="mt-6 pt-4 border-t border-[#E1DFDA] text-xs text-[#5D6C73] text-center">
          Accounts are created by your workspace administrator.
        </p>
      </div>
    </main>
  );
}
