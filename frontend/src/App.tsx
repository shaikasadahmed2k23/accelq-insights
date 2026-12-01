import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { RequireAuth } from "./auth/RequireAuth";
import { AppLayout } from "./layout/AppLayout";
import { MAIN_NAV, SETTINGS_NAV } from "./layout/nav";
import { LoginPage } from "./pages/LoginPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { ExecutionsPage } from "./pages/executions/ExecutionsPage";
import { RunDetailPage } from "./pages/executions/RunDetailPage";
import { AssetsPage } from "./pages/assets/AssetsPage";
import { FlakinessPage } from "./pages/flakiness/FlakinessPage";
import { RegressionPage } from "./pages/regression/RegressionPage";
import { SettingsPage } from "./pages/settings/SettingsPage";
import { SnapshotPage } from "./pages/SnapshotPage";
import { UserDetailPage } from "./pages/users/UserDetailPage";
import { UsersPage } from "./pages/users/UsersPage";

const BUILT = new Set(["/snapshot", "/users", "/executions", "/assets", "/flakiness", "/regression", "/settings"]);

/** "/" and unknown paths go to Snapshot, keeping the query string (shared links stay intact). */
function ToSnapshot() {
  const { search } = useLocation();
  return <Navigate to={{ pathname: "/snapshot", search }} replace />;
}

/** Old nav paths, kept so earlier links still work. */
function Moved({ to }: { to: string }) {
  const { search } = useLocation();
  return <Navigate to={{ pathname: to, search }} replace />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path="/snapshot" element={<SnapshotPage />} />
        <Route path="/executions" element={<ExecutionsPage />} />
        <Route path="/executions/runs/:runId" element={<RunDetailPage />} />
        <Route path="/flakiness" element={<FlakinessPage />} />
        <Route path="/regression" element={<RegressionPage />} />
        <Route path="/regression-time" element={<Moved to="/regression" />} />
        <Route path="/users" element={<UsersPage />} />
        <Route path="/users/:userId" element={<UserDetailPage />} />
        <Route path="/user-activity" element={<Moved to="/users" />} />
        <Route path="/assets" element={<AssetsPage />} />
        <Route path="/asset-building" element={<Moved to="/assets" />} />
        <Route path="/settings" element={<SettingsPage />} />
        {[...MAIN_NAV, SETTINGS_NAV]
          .filter((item) => !BUILT.has(item.path))
          .map((item) => (
            <Route key={item.path} path={item.path} element={<PlaceholderPage title={item.title} />} />
          ))}
        <Route path="*" element={<ToSnapshot />} />
      </Route>
    </Routes>
  );
}
