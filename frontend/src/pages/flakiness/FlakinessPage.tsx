import { useAppSettings, useFlakinessByDimension, useFlakinessSummary, useFlakyTests } from "../../api/queries";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { DimensionCard, FlakinessKpis, FlakyTestsCard, ProjectFlakinessTable } from "./FlakinessCards";
import { FlakinessControls } from "./FlakinessControls";
import { settingsDefaults, useFlakinessParams } from "./params";

/** The viewer's IANA time zone, for the hour-of-day buckets. */
const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export function FlakinessPage() {
  const { filters, update } = useFilters();
  const { params, setControl, resetControls, setDimension } = useFlakinessParams();
  const { overrides, dimension } = params;

  const settings = useAppSettings(filters.tenant_id);
  const summary = useFlakinessSummary(filters, overrides);
  const tests = useFlakyTests(filters, overrides, 20);
  const byDimension = useFlakinessByDimension(filters, overrides, dimension, TIME_ZONE);
  useReportPageMeta([summary.data?.meta, tests.data?.meta, byDimension.data?.meta]);

  const defaults = settings.data ? settingsDefaults(settings.data.data) : undefined;
  const threshold = summary.data?.data.params.threshold_pct ?? overrides.threshold_pct ?? defaults?.threshold_pct ?? 0;

  const addProject = (projectId: number) => update({ project_ids: [...filters.project_ids, projectId] });

  return (
    <div className="space-y-3">
      <FlakinessControls overrides={overrides} defaults={defaults} onChange={setControl} onReset={resetControls} />
      <FlakinessKpis query={summary} />
      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-[1fr_1.15fr]">
        <ProjectFlakinessTable query={summary} selected={filters.project_ids} onAddProject={addProject} />
        <DimensionCard query={byDimension} by={dimension} onBy={setDimension} tz={TIME_ZONE} threshold={threshold} />
      </div>
      <FlakyTestsCard query={tests} threshold={threshold} />
    </div>
  );
}
