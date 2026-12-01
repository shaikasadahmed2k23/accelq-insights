import { useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { api, ApiError } from "../api/client";

/** Only same-app paths are allowed as a post-login target (no open redirects). */
function safeNext(next: string | null): string {
  return next?.startsWith("/") && !next.startsWith("//") && !next.startsWith("/login") ? next : "/snapshot";
}

export function LoginPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const user = await api.post("/auth/login", { body: { username, password }, redirectOn401: false });
      queryClient.setQueryData(["auth", "me"], user);
      navigate(safeNext(params.get("next")), { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setError("Incorrect username or password.");
      else if (err instanceof ApiError && err.status === 503) setError("Sign-in is not configured on the server.");
      else setError("Can't reach the server. Try again.");
      setSubmitting(false);
    }
  };

  const input = "h-10 w-full rounded border border-border bg-surface px-3 text-[14px] text-text outline-none focus:border-accent";

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4">
      <div className="w-full max-w-[360px]">
        <div className="mb-6 flex items-center gap-2.5">
          <span aria-hidden className="flex h-9 w-9 items-center justify-center rounded bg-accent text-white">
            <Check className="h-5 w-5" strokeWidth={3} />
          </span>
          <span className="text-[15px] font-medium text-text">Test Execution Insights</span>
        </div>
        <form onSubmit={(e) => void submit(e)} className="space-y-4 rounded border border-border bg-surface p-6">
          <h1 className="text-[18px] font-semibold text-text">Sign in</h1>
          <label className="block space-y-1.5">
            <span className="text-[13px] font-medium text-text">Username</span>
            <input
              name="username"
              autoComplete="username"
              autoFocus
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className={input}
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-[13px] font-medium text-text">Password</span>
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={input}
            />
          </label>
          {error && (
            <p role="alert" className="text-[13px] text-fail">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={submitting}
            className="h-10 w-full rounded bg-accent text-[14px] font-medium text-white hover:bg-accent-hover disabled:bg-neutral"
          >
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}
