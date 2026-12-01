/**
 * Flakiness page state kept in the URL: the four definition controls (absent = the tenant's
 * Settings value, applied by the server) and the dimension shown in "Flakiness by dimension".
 */
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { FlakinessDimension, FlakinessOverrides } from "../../api/queries";
import type { AppSettings } from "../../api/types";

export type ControlKey = keyof Required<FlakinessOverrides>;
/** Effective (non-null) value of every control. */
export type FlakinessValues = Record<ControlKey, number>;

export type ControlSpec = { key: ControlKey; param: string; label: string; min: number; max: number; integer: boolean; suffix?: string };

/** Same bounds the API enforces (app/api/routes/flakiness.py). */
export const CONTROLS: readonly ControlSpec[] = [
  { key: "min_runs", param: "min_runs", label: "Min runs", min: 2, max: 1000, integer: true },
  { key: "threshold_pct", param: "threshold_pct", label: "Flakiness threshold", min: 0, max: 100, integer: false, suffix: "%" },
  { key: "last_n", param: "last_n", label: "Last N runs", min: 2, max: 500, integer: true },
  { key: "outage_threshold_pct", param: "outage_pct", label: "Outage threshold", min: 0, max: 100, integer: false, suffix: "%" },
];

export const DIMENSIONS: readonly { key: FlakinessDimension; label: string }[] = [
  { key: "environment", label: "Environment" },
  { key: "browser", label: "Browser" },
  { key: "hour_of_day", label: "Hour of day" },
];

const DIMENSION_PARAM = "flaky_by";
const DIMENSION_SET = new Set<string>(DIMENSIONS.map((d) => d.key));

export type FlakinessParams = { overrides: FlakinessOverrides; dimension: FlakinessDimension };

export function parseFlakinessParams(search: URLSearchParams): FlakinessParams {
  const overrides: FlakinessOverrides = {};
  for (const c of CONTROLS) {
    const raw = search.get(c.param);
    if (raw === null || raw.trim() === "") continue;
    const n = Number(raw);
    if (Number.isFinite(n) && n >= c.min && n <= c.max && (!c.integer || Number.isInteger(n))) overrides[c.key] = n;
  }
  const by = search.get(DIMENSION_PARAM) ?? "environment";
  return { overrides, dimension: DIMENSION_SET.has(by) ? (by as FlakinessDimension) : "environment" };
}

export function useFlakinessParams() {
  const [search, setSearch] = useSearchParams();
  const key = search.toString();
  const params = useMemo(() => parseFlakinessParams(new URLSearchParams(key)), [key]);

  const setControl = useCallback(
    (control: ControlKey, value: number | null) => {
      const spec = CONTROLS.find((c) => c.key === control);
      if (!spec) return;
      setSearch((current) => {
        const next = new URLSearchParams(current);
        if (value === null) next.delete(spec.param);
        else next.set(spec.param, String(value));
        return next;
      });
    },
    [setSearch],
  );

  const resetControls = useCallback(() => {
    setSearch((current) => {
      const next = new URLSearchParams(current);
      for (const c of CONTROLS) next.delete(c.param);
      return next;
    });
  }, [setSearch]);

  const setDimension = useCallback(
    (by: FlakinessDimension) => {
      setSearch((current) => {
        const next = new URLSearchParams(current);
        if (by === "environment") next.delete(DIMENSION_PARAM);
        else next.set(DIMENSION_PARAM, by);
        return next;
      });
    },
    [setSearch],
  );

  return { params, setControl, resetControls, setDimension };
}

/** The tenant's Settings values, keyed like the page controls. */
export function settingsDefaults(s: AppSettings): FlakinessValues {
  return {
    min_runs: s.flaky_min_runs,
    threshold_pct: s.flaky_threshold_pct,
    last_n: s.flaky_last_n_runs,
    outage_threshold_pct: s.outage_fail_threshold_pct,
  };
}

/** Settings defaults with the URL overrides applied. */
export function effectiveValues(defaults: FlakinessValues, overrides: FlakinessOverrides): FlakinessValues {
  const out = { ...defaults };
  for (const c of CONTROLS) {
    const v = overrides[c.key];
    if (typeof v === "number") out[c.key] = v;
  }
  return out;
}
