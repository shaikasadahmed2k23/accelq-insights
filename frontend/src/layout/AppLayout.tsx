import { Outlet, useLocation } from "react-router-dom";

import { FilterBar } from "../components/FilterBar";
import { PageMetaProvider } from "../filters/PageMetaProvider";
import { ALL_NAV } from "./nav";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

/** Sidebar + top bar + global filter bar around every signed-in page. */
export function AppLayout() {
  const { pathname } = useLocation();
  const page = ALL_NAV.find((item) => pathname.startsWith(item.path));
  const showFilters = page?.path !== "/settings";

  return (
    <PageMetaProvider>
      <div className="flex min-h-screen bg-bg">
        <Sidebar />
        <main className="min-w-0 flex-1 px-6 pb-6 pt-4">
          <TopBar title={page?.title ?? ""} />
          {showFilters && (
            <div className="pt-3">
              <FilterBar />
            </div>
          )}
          <div className="pt-3">
            <Outlet />
          </div>
        </main>
      </div>
    </PageMetaProvider>
  );
}
