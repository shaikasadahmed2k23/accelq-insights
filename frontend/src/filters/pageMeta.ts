/**
 * Pages report the `meta` of the responses they render. The shell uses them to
 *   - grey out filters no query on the page uses (meta.filters_applied.ignored), and
 *   - show the "Demo data" pill (meta.data_source).
 */
import { createContext, useContext, useEffect, useMemo } from "react";

import type { Meta } from "../api/types";

export type PageMetaRegistry = {
  metas: readonly Meta[];
  setMetas: (metas: readonly Meta[]) => void;
};

export const PageMetaContext = createContext<PageMetaRegistry | null>(null);

function usePageMetaRegistry(): PageMetaRegistry {
  const registry = useContext(PageMetaContext);
  if (!registry) throw new Error("PageMetaProvider is missing");
  return registry;
}

/** Called by a page with the metas of all its queries (undefined while loading). */
export function useReportPageMeta(metas: readonly (Meta | undefined)[]): void {
  const { setMetas } = usePageMetaRegistry();
  const loaded = metas.filter((m): m is Meta => m !== undefined);
  // Stable dependency: only re-report when the content changes.
  const signature = JSON.stringify(loaded.map((m) => [m.data_source, m.filters_applied.ignored]));
  useEffect(() => {
    setMetas(loaded);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `signature` captures the content of `loaded`
  }, [signature, setMetas]);
  useEffect(() => () => setMetas([]), [setMetas]);
}

/** Filter params that no query on the current page applies. */
export function usePageIgnored(): ReadonlySet<string> {
  const { metas } = usePageMetaRegistry();
  return useMemo(() => {
    const first = metas[0];
    if (!first) return new Set<string>();
    const ignored = new Set(first.filters_applied.ignored);
    for (const meta of metas.slice(1)) {
      const theirs = new Set(meta.filters_applied.ignored);
      for (const key of ignored) if (!theirs.has(key)) ignored.delete(key);
    }
    return ignored;
  }, [metas]);
}

export function usePageDataSources(): ReadonlySet<Meta["data_source"]> {
  const { metas } = usePageMetaRegistry();
  return useMemo(() => new Set(metas.map((m) => m.data_source)), [metas]);
}
