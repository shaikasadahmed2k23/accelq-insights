import { useQueryClient } from "@tanstack/react-query";
import { Check, LogOut } from "lucide-react";
import { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { api } from "../api/client";
import { useMe } from "../api/queries";
import { filterSearch } from "../filters/filters";
import { MAIN_NAV, SETTINGS_NAV, type NavItem } from "./nav";

function NavEntry({ item, search }: { item: NavItem; search: string }) {
  const Icon = item.icon;
  return (
    <NavLink
      to={{ pathname: item.path, search }}
      className={({ isActive }) =>
        `flex h-10 items-center gap-3 rounded px-3 text-[15px] ${isActive ? "bg-accent font-medium text-white" : "text-text hover:bg-subtle"}`
      }
    >
      <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.75} aria-hidden />
      {item.title}
    </NavLink>
  );
}

export function Sidebar() {
  const location = useLocation();
  // Carry the global filters across pages.
  const search = filterSearch(new URLSearchParams(location.search));
  const me = useMe();
  const queryClient = useQueryClient();
  const [signingOut, setSigningOut] = useState(false);

  const logout = async () => {
    setSigningOut(true);
    try {
      await api.post("/auth/logout", { redirectOn401: false });
    } finally {
      queryClient.clear();
      window.location.assign("/login");
    }
  };

  return (
    <aside className="w-[212px] shrink-0 border-r border-border bg-surface">
      <div className="sticky top-0 flex h-screen flex-col px-3 py-4">
      <div className="mb-4 flex items-center gap-2.5 border-b border-border px-1 pb-4">
        <span aria-hidden className="flex h-9 w-9 shrink-0 items-center justify-center rounded bg-accent text-white">
          <Check className="h-5 w-5" strokeWidth={3} />
        </span>
        <span className="text-[15px] font-medium leading-[18px] text-text">
          Test Execution
          <br />
          Insights
        </span>
      </div>

      <nav aria-label="Main" className="flex flex-1 flex-col gap-1">
        {MAIN_NAV.map((item) => (
          <NavEntry key={item.path} item={item} search={search} />
        ))}
      </nav>

      <div className="space-y-1 border-t border-border pt-3">
        <NavEntry item={SETTINGS_NAV} search={search} />
        <div className="flex h-10 items-center justify-between px-3 text-[13px] text-muted">
          <span className="truncate" title="Signed in">
            {me.data?.username ?? ""}
          </span>
          <button
            type="button"
            onClick={() => void logout()}
            disabled={signingOut}
            className="inline-flex items-center gap-1.5 rounded px-1.5 py-1 font-medium hover:bg-subtle hover:text-text"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden />
            Log out
          </button>
        </div>
      </div>
    </div>
    </aside>
  );
}
