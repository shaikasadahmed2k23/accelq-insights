import { useBreakdown, type BreakdownBy } from "../../api/queries";
import type { BreakdownItem, FilterOptions } from "../../api/types";
import { BarList, type BarListRow } from "../../components/BarList";
import { Card, StateBody } from "../../components/Card";
import { Legend } from "../../components/Legend";
import { SegmentedControl } from "../../components/SegmentedControl";
import { Skeleton } from "../../components/Skeleton";
import type { DimensionKey, Filters } from "../../filters/filters";
import { cardState } from "../../lib/cardState";
import { formatCount, formatPct, humanize } from "../../lib/format";
import { availableBreakdowns, BREAKDOWNS } from "./params";

const NOT_AVAILABLE = "Not available from ACCELQ API yet";

/** Which global filter a breakdown row adds to (trigger has no global filter). */
function filterFor(by: BreakdownBy, item: BreakdownItem): { param: DimensionKey; value: string | number } | null {
  if (item.key === null) return null;
  switch (by) {
    case "project":
      return { param: "project_ids", value: Number(item.key) };
    case "job":
      return { param: "job_ids", value: Number(item.key) };
    case "environment":
      return { param: "environments", value: item.key };
    case "browser":
      return { param: "browsers", value: item.key };
    case "os":
      return { param: "os", value: item.key };
    case "trigger":
      return null;
  }
}

function label(by: BreakdownBy, item: BreakdownItem): string {
  if (by === "environment" || by === "trigger") return humanize(item.label);
  return item.label;
}

type BreakdownCardProps = {
  filters: Filters;
  by: BreakdownBy;
  options: FilterOptions | undefined;
  onBy: (by: BreakdownBy) => void;
  onAddFilter: (patch: Partial<Filters>) => void;
};

export function BreakdownCard({ filters, by, options, onBy, onAddFilter }: BreakdownCardProps) {
  const available = availableBreakdowns(options);
  const query = useBreakdown(filters, by);
  const items = query.data?.data ?? [];
  const state = cardState(query, items.length === 0 && "No runs in this period for the selected filters.");

  const rows: BarListRow[] = items.map((item) => {
    const target = filterFor(by, item);
    const current: readonly (string | number)[] = target ? filters[target.param] : [];
    const selected = target !== null && current.includes(target.value);
    const name = label(by, item);
    return {
      key: item.key ?? "none",
      label: name,
      segments: [
        { label: "Pass", value: item.pass_count, color: "var(--pass)" },
        { label: "Fail", value: item.fail_count, color: "var(--fail)" },
        { label: "Skipped", value: item.skipped_count, color: "var(--neutral-soft)" },
      ],
      values: [formatCount(item.runs), formatPct(item.pass_rate)],
      selected,
      ...(target && !selected
        ? {
            onClick: () => onAddFilter({ [target.param]: [...current, target.value] }),
            actionLabel: `Add ${name} to the filters`,
          }
        : {}),
    };
  });

  return (
    <Card>
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">Breakdown</h2>
        <SegmentedControl
          label="Break down by"
          size="sm"
          value={by}
          onSelect={onBy}
          segments={BREAKDOWNS.map((b) => ({ ...b, ...(available[b.key] ? {} : { disabledReason: NOT_AVAILABLE }) }))}
        />
      </header>
      <StateBody
        state={state}
        skeleton={
          <div className="space-y-3 py-1">
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-4 w-full" />
            ))}
          </div>
        }
      >
        {() => (
          <>
            <div className="max-h-[300px] overflow-y-auto">
              <BarList label={`Runs by ${by}`} rows={rows} valueHeaders={["Runs", "Pass rate"]} />
            </div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <Legend
                align="left"
                items={[
                  { label: "Pass", color: "var(--pass)" },
                  { label: "Fail", color: "var(--fail)" },
                  { label: "Skipped", color: "var(--neutral-soft)" },
                ]}
              />
              <p className="text-[12px] text-muted">
                {by === "trigger"
                  ? "Trigger is not a dashboard filter, so these rows don't drill down."
                  : "Bars show test results. Click a row to add it to the filters."}
              </p>
            </div>
          </>
        )}
      </StateBody>
    </Card>
  );
}
