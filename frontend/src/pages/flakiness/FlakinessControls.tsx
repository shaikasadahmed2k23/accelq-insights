import { Info } from "lucide-react";
import { useState } from "react";

import type { FlakinessOverrides } from "../../api/queries";
import { Card } from "../../components/Card";
import { NumberField } from "../../components/NumberField";
import { Popover } from "../../components/Popover";
import { Skeleton } from "../../components/Skeleton";
import { CONTROLS, effectiveValues, type ControlKey, type FlakinessValues } from "./params";

/** The flakiness definition in plain English: it has to be agreed with the client, so it is on screen. */
function Definitions({ values }: { values: FlakinessValues }) {
  return (
    <div className="w-[420px] space-y-2.5 p-4 text-[13px] leading-5 text-text">
      <h3 className="text-[14px] font-semibold">How flakiness is calculated</h3>
      <p>
        <span className="font-semibold">Flip rate.</span> For each test we take its last {values.last_n} results (final attempt per run, pass
        or fail only) and count how often the result changes from one run to the next. Flakiness rate = flips ÷ (runs − 1). PPPPP is 0%,
        PFPFP is 100%.
      </p>
      <p>
        <span className="font-semibold">Flaky test.</span> Flakiness rate at or above {values.threshold_pct}%, or the test both passed and
        failed on the same build (the code didn&apos;t change, the result did).
      </p>
      <p>
        <span className="font-semibold">Rerun-to-pass.</span> Of the failed attempts that were retried in the same run, the share that later
        passed. Outage runs are left out here too: a retry in a broken environment says nothing about the test.
      </p>
      <p>
        <span className="font-semibold">Low confidence.</span> Tests with fewer than {values.min_runs} results are listed but muted, and left
        out of the rates and the flaky count.
      </p>
      <p>
        <span className="font-semibold">Outage exclusion.</span> A run where more than {values.outage_threshold_pct}% of tests failed is
        treated as an environment outage and left out, so one bad deploy can&apos;t make stable tests look flaky.
      </p>
      <p className="text-muted">Overall and per-project rates pool flips over all confident tests, so tests with more history weigh more.</p>
    </div>
  );
}

type FlakinessControlsProps = {
  overrides: FlakinessOverrides;
  defaults: FlakinessValues | undefined;
  onChange: (key: ControlKey, value: number | null) => void;
  onReset: () => void;
};

/** Page-level definition controls. Values equal to the Settings default are dropped from the URL. */
export function FlakinessControls({ overrides, defaults, onChange, onReset }: FlakinessControlsProps) {
  const [infoOpen, setInfoOpen] = useState(false);
  const changed = Object.keys(overrides).length > 0;

  if (!defaults) {
    return (
      <Card className="flex items-center gap-4">
        {CONTROLS.map((c) => (
          <Skeleton key={c.key} className="h-12 w-28" />
        ))}
      </Card>
    );
  }
  const values = effectiveValues(defaults, overrides);

  return (
    <Card className="flex flex-wrap items-start gap-x-5 gap-y-1 pb-1 pt-3">
      <div data-testid="flakiness-controls" className="flex flex-wrap items-start gap-x-5">
        {CONTROLS.map((c) => (
          <NumberField
            key={c.key}
            label={c.label}
            value={values[c.key]}
            min={c.min}
            max={c.max}
            step={c.integer ? 1 : 0.5}
            integer={c.integer}
            suffix={c.suffix}
            validate={
              c.key === "min_runs"
                ? (v) => (v > values.last_n ? "Can't exceed Last N runs" : null)
                : c.key === "last_n"
                  ? (v) => (v < values.min_runs ? "Must be ≥ Min runs" : null)
                  : undefined
            }
            onCommit={(v) => onChange(c.key, v === defaults[c.key] ? null : v)}
          />
        ))}
      </div>
      <div className="ml-auto flex h-[52px] items-center gap-4 self-start">
        {changed ? (
          <button type="button" onClick={onReset} className="text-[13px] font-medium text-accent underline-offset-2 hover:underline">
            Reset to defaults
          </button>
        ) : (
          <span className="text-[13px] text-muted">Using Settings defaults</span>
        )}
        <Popover
          open={infoOpen}
          onOpenChange={setInfoOpen}
          align="right"
          trigger={
            <button
              type="button"
              aria-expanded={infoOpen}
              onClick={() => setInfoOpen((o) => !o)}
              className="inline-flex h-8 items-center gap-1.5 rounded border border-border bg-surface px-2.5 text-[13px] font-medium text-text hover:bg-subtle"
            >
              <Info className="h-4 w-4 text-muted" aria-hidden />
              How flakiness is calculated
            </button>
          }
        >
          <Definitions values={values} />
        </Popover>
      </div>
    </Card>
  );
}
