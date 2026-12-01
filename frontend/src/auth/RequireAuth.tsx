import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { ApiError } from "../api/client";
import { useMe } from "../api/queries";
import { ErrorState } from "../components/ErrorState";

/** GET /auth/me guards every signed-in route. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const me = useMe();
  const location = useLocation();

  if (me.isPending) {
    return <div aria-busy className="min-h-screen bg-bg" />;
  }
  if (me.isError) {
    if (me.error instanceof ApiError && me.error.status === 401) {
      const next = `${location.pathname}${location.search}`;
      return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
    }
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg">
        <ErrorState message="Can't reach the server." onRetry={() => void me.refetch()} />
      </div>
    );
  }
  return <>{children}</>;
}
