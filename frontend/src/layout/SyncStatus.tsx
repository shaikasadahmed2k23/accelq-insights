import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { useFilterOptions, useSyncStatus } from "../api/queries";
import { useFilters } from "../filters/useFilters";
import { formatClock, formatDateTime, formatRelative } from "../lib/format";
import { useNow } from "../lib/useNow";

/** "Last synced 12 min ago · Next sync 13:00" for the current tenant, refreshed every minute. */
export function SyncStatus() {
  const { filters } = useFilters();
  const status = useSyncStatus();
  const options = useFilterOptions(filters.tenant_id);
  const now = useNow();
  const queryClient = useQueryClient();
  const fetching = useIsFetching() > 0;

  // The server picks the default tenant when the URL has none; meta echoes which one it used.
  const tenantId = filters.tenant_id ?? options.data?.meta.filters_applied.tenant_id;
  const tenant = status.data?.find((t) => t.tenant_id === tenantId);
  const isDemo = options.data?.meta.data_source === "demo";

  let text: string;
  let title: string | undefined;
  if (status.isPending || options.isPending) text = "Checking sync…";
  else if (status.isError) text = "Sync status unavailable";
  else if (!tenant?.last_synced_at) text = isDemo ? "Demo tenant · not synced from ACCELQ" : "Not synced yet";
  else {
    const next = tenant.next_sync_at ? ` · Next sync ${formatClock(tenant.next_sync_at)}` : "";
    text = `Last synced ${formatRelative(tenant.last_synced_at, now)}${next}`;
    title = `Last successful sync: ${formatDateTime(tenant.last_synced_at)}`;
  }
  const failed = tenant?.last_status === "failed";

  return (
    <div className="flex items-center gap-2 text-[13px] text-text" title={title}>
      <button
        type="button"
        aria-label="Refresh data"
        title="Refresh data"
        onClick={() => void queryClient.invalidateQueries()}
        className="rounded p-1 text-muted hover:bg-subtle hover:text-text"
      >
        <RefreshCw className={`h-4 w-4 ${fetching ? "animate-spin" : ""}`} aria-hidden />
      </button>
      <span>{text}</span>
      {failed && (
        <span className="font-medium text-fail" title={tenant.last_error ?? undefined}>
          · Last sync failed
        </span>
      )}
    </div>
  );
}
