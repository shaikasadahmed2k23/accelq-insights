/** Regression page state in the URL: the picked nominated job and "Passed runs only". */
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

export type RegressionParams = { jobId: number | null; passedOnly: boolean };

const JOB = "regression_job";
const PASSED = "passed_only";

export function parseRegressionParams(search: URLSearchParams): RegressionParams {
  const id = Number(search.get(JOB));
  return { jobId: Number.isInteger(id) && id > 0 ? id : null, passedOnly: search.get(PASSED) === "true" };
}

export function useRegressionParams(): [RegressionParams, (patch: Partial<RegressionParams>) => void] {
  const [search, setSearch] = useSearchParams();
  const key = search.toString();
  const params = useMemo(() => parseRegressionParams(new URLSearchParams(key)), [key]);
  const update = useCallback(
    (patch: Partial<RegressionParams>) => {
      setSearch((current) => {
        const next = { ...parseRegressionParams(current), ...patch };
        const out = new URLSearchParams(current);
        if (next.jobId === null) out.delete(JOB);
        else out.set(JOB, String(next.jobId));
        if (next.passedOnly) out.set(PASSED, "true");
        else out.delete(PASSED);
        return out;
      });
    },
    [setSearch],
  );
  return [params, update];
}
