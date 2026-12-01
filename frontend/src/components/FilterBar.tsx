import { X } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useFilterOptions } from "../api/queries";
import { DateRangeForm } from "../filters/DateRangePopover";
import { RANGES, type FilterParam, type RangeKey } from "../filters/filters";
import {
  browserOsOptions,
  browserOsValues,
  environmentOptions,
  filterChips,
  jobOptions,
  projectOptions,
  splitBrowserOs,
} from "../filters/filterOptions";
import { usePageIgnored } from "../filters/pageMeta";
import { useFilters } from "../filters/useFilters";
import { formatDateSpan } from "../lib/format";
import { MultiSelect } from "./MultiSelect";
import { Popover } from "./Popover";
import { SegmentedControl } from "./SegmentedControl";
import { Toggle } from "./Toggle";
import { Tooltip } from "./Tooltip";

const NOT_USED = "Not used on this page";

/** Wraps a control in the "Not used on this page" tooltip when the page ignores it. */
function MaybeIgnored({ ignored, children }: { ignored: boolean; children: ReactNode }) {
  return ignored ? <Tooltip content={NOT_USED}>{children}</Tooltip> : <>{children}</>;
}

/** Global filter bar (range, compare, dimensions) plus removable chips for active filters. */
export function FilterBar() {
  const { filters, update } = useFilters();
  const options = useFilterOptions(filters.tenant_id);
  const ignored = usePageIgnored();
  const [customOpen, setCustomOpen] = useState(false);

  const data = options.data?.data;
  const isIgnored = (...params: FilterParam[]) => params.every((p) => ignored.has(p));
  const chips = filterChips(filters, data);

  const selectRange = (key: RangeKey) => {
    if (key === "custom") setCustomOpen(true);
    else update({ range: key, from: null, to: null });
  };

  const segments = RANGES.map((r) => ({
    key: r.key,
    label: r.key === "custom" && filters.range === "custom" && filters.from && filters.to ? formatDateSpan(filters.from, filters.to) : r.label,
  }));

  return (
    <div className="space-y-2.5">
      <div role="group" aria-label="Filters" className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <MaybeIgnored ignored={isIgnored("range")}>
          <Popover
            open={customOpen}
            onOpenChange={setCustomOpen}
            trigger={
              <SegmentedControl label="Date range" segments={segments} value={filters.range} onSelect={selectRange} dimmed={isIgnored("range")} />
            }
            align="right"
          >
            <DateRangeForm
              initialFrom={filters.from}
              initialTo={filters.to}
              onCancel={() => setCustomOpen(false)}
              onApply={(from, to) => {
                update({ range: "custom", from, to });
                setCustomOpen(false);
              }}
            />
          </Popover>
        </MaybeIgnored>

        <MaybeIgnored ignored={isIgnored("compare")}>
          <Toggle
            label="Compare to previous period"
            checked={filters.compare}
            onChange={(compare) => update({ compare })}
            dimmed={isIgnored("compare")}
          />
        </MaybeIgnored>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <MaybeIgnored ignored={isIgnored("project_ids")}>
            <MultiSelect
              label="Project"
              options={projectOptions(data)}
              selected={filters.project_ids.map(String)}
              onChange={(v) => update({ project_ids: v.map(Number) })}
              dimmed={isIgnored("project_ids")}
              loading={options.isPending}
            />
          </MaybeIgnored>
          <MaybeIgnored ignored={isIgnored("job_ids")}>
            <MultiSelect
              label="Job / Suite"
              options={jobOptions(data, filters.project_ids)}
              selected={filters.job_ids.map(String)}
              onChange={(v) => update({ job_ids: v.map(Number) })}
              dimmed={isIgnored("job_ids")}
              loading={options.isPending}
            />
          </MaybeIgnored>
          <MaybeIgnored ignored={isIgnored("environments")}>
            <MultiSelect
              label="Environment"
              options={environmentOptions(data)}
              selected={filters.environments}
              onChange={(environments) => update({ environments })}
              dimmed={isIgnored("environments")}
              loading={options.isPending}
            />
          </MaybeIgnored>
          <MaybeIgnored ignored={isIgnored("browsers", "os")}>
            <MultiSelect
              label="Browser / OS"
              options={browserOsOptions(data)}
              selected={browserOsValues(filters)}
              onChange={(v) => update(splitBrowserOs(v))}
              dimmed={isIgnored("browsers", "os")}
              loading={options.isPending}
            />
          </MaybeIgnored>
        </div>
      </div>

      {chips.length > 0 && (
        <ul aria-label="Active filters" className="flex flex-wrap items-center gap-2">
          {chips.map((chip) => {
            const dimmed = ignored.has(chip.param);
            const pill = (
              <span
                className={`inline-flex h-7 items-center gap-1.5 rounded-full border border-border bg-subtle pl-3 pr-1.5 text-[13px] ${
                  dimmed ? "text-neutral" : "text-text"
                }`}
              >
                {chip.label}
                <button
                  type="button"
                  aria-label={`Remove filter ${chip.label}`}
                  onClick={() => update(chip.remove(filters))}
                  className="rounded-full p-0.5 text-muted hover:bg-border hover:text-text"
                >
                  <X className="h-3.5 w-3.5" aria-hidden />
                </button>
              </span>
            );
            return <li key={chip.id}>{dimmed ? <Tooltip content={NOT_USED}>{pill}</Tooltip> : pill}</li>;
          })}
          {chips.length > 1 && (
            <li>
              <button
                type="button"
                onClick={() => update({ project_ids: [], job_ids: [], environments: [], browsers: [], os: [] })}
                className="px-1 text-[13px] font-medium text-muted hover:text-text hover:underline"
              >
                Clear all
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
