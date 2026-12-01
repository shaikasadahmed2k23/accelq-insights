import { Info } from "lucide-react";

import type { Meta } from "../api/types";

/**
 * Group 3 pages (users, assets): when the API says the source is not yet confirmed with ACCELQ,
 * say so above everything else. Demo data is already flagged by the top-bar pill.
 */
export function SourceBanner({ metas }: { metas: readonly (Meta | undefined)[] }) {
  if (!metas.some((m) => m?.data_source === "unconfirmed")) return null;
  return (
    <p
      role="note"
      data-testid="unconfirmed-banner"
      className="flex items-center gap-2 rounded border border-border bg-subtle px-3 py-2 text-[13px] text-muted"
    >
      <Info className="h-4 w-4 shrink-0" aria-hidden />
      User and asset data source is not yet confirmed with ACCELQ. Figures are shown for layout only.
    </p>
  );
}
