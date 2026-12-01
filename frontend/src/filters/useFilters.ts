import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { parseFilters, writeFilters, type Filters } from "./filters";

export type FiltersApi = {
  filters: Filters;
  /** Merge a patch into the current filters and write it to the URL (new history entry). */
  update: (patch: Partial<Filters>) => void;
  /** Replace the filter part of the URL with an already-normalised query string. */
  replaceSearch: (search: URLSearchParams) => void;
};

/** Page-level params that only make sense for one set of filters: reset when filters change. */
const RESET_ON_FILTER_CHANGE = ["runs_page"];

function resetPaging(params: URLSearchParams): URLSearchParams {
  for (const key of RESET_ON_FILTER_CHANGE) params.delete(key);
  return params;
}

export function useFilters(): FiltersApi {
  const [params, setParams] = useSearchParams();
  // Memoised on the string so every component sees a stable object for the same URL.
  const key = params.toString();
  const filters = useMemo(() => parseFilters(new URLSearchParams(key)), [key]);

  const update = useCallback(
    (patch: Partial<Filters>) => {
      setParams((current) => resetPaging(writeFilters({ ...parseFilters(current), ...patch }, current)));
    },
    [setParams],
  );

  const replaceSearch = useCallback(
    (search: URLSearchParams) => {
      setParams((current) => {
        return resetPaging(writeFilters(parseFilters(search), current));
      });
    },
    [setParams],
  );

  return { filters, update, replaceSearch };
}
