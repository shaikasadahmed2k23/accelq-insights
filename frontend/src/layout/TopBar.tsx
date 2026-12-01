import { Link2 } from "lucide-react";

import { useFilterOptions } from "../api/queries";
import { Badge } from "../components/Badge";
import { usePageDataSources } from "../filters/pageMeta";
import { useFilters } from "../filters/useFilters";
import { useToast } from "../lib/toast";
import { SavedViews } from "./SavedViews";
import { SyncStatus } from "./SyncStatus";

export function TopBar({ title }: { title: string }) {
  const toast = useToast();
  const { filters } = useFilters();
  const options = useFilterOptions(filters.tenant_id);
  const pageSources = usePageDataSources();
  const isDemo = pageSources.has("demo") || options.data?.meta.data_source === "demo";

  const share = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      toast("Link copied");
    } catch {
      toast("Couldn't copy, copy the address bar instead");
    }
  };

  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border pb-3.5">
      <h1 className="text-[28px] font-semibold leading-9 tracking-[-0.01em] text-text">{title}</h1>
      {isDemo && (
        <Badge title="This tenant shows generated demo data, not data collected from ACCELQ.">Demo data</Badge>
      )}
      <div className="ml-auto flex items-center gap-3">
        <SyncStatus />
        <span aria-hidden className="h-6 w-px bg-border" />
        <SavedViews />
        <button
          type="button"
          onClick={() => void share()}
          className="inline-flex h-9 items-center gap-2 rounded bg-accent px-3.5 text-[14px] font-medium text-white hover:bg-accent-hover"
        >
          <Link2 className="h-4 w-4" aria-hidden />
          Share link
        </button>
      </div>
    </header>
  );
}
