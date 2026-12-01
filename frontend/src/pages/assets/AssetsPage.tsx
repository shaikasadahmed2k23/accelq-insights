import {
  useAppSettings,
  useAssetMaintenance,
  useAssetsByCreator,
  useAssetSummary,
  useAssetTimeseries,
  useAssetVelocity,
  useReuseRatio,
  useStaleAssets,
} from "../../api/queries";
import { SourceBanner } from "../../components/SourceBanner";
import { rangeDays } from "../../filters/filters";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { AssetKpis, AssetsOverTimeCard, CreationCard, MaintenanceCard, ReuseCard, StaleCard, VelocityCard } from "./AssetsCards";
import { STALE_PAGE_SIZE, useAssetsParams } from "./params";

export function AssetsPage() {
  const { filters } = useFilters();
  const [params, setParams] = useAssetsParams();

  const settings = useAppSettings(filters.tenant_id);
  const summary = useAssetSummary(filters, params.staleDays);
  // Cumulative growth over a short range needs more than two or three monthly points.
  const granularity = params.mode === "cumulative" && rangeDays(filters) <= 92 ? "week" : "month";
  const timeseries = useAssetTimeseries(filters, params.mode, granularity);
  const byCreator = useAssetsByCreator(filters);
  const velocity = useAssetVelocity(filters, params.sprintDays);
  const reuse = useReuseRatio(filters);
  const maintenance = useAssetMaintenance(filters);
  const stale = useStaleAssets(filters, {
    days: params.staleDays,
    page: params.stalePage,
    pageSize: STALE_PAGE_SIZE,
    sort: params.staleSort,
  });
  const metas = [summary.data?.meta, timeseries.data?.meta, byCreator.data?.meta, velocity.data?.meta];
  useReportPageMeta(metas);

  const settingsDays = settings.data?.data.stale_asset_days;
  const staleDays = params.staleDays ?? settingsDays;

  return (
    <div className="space-y-3">
      <SourceBanner metas={metas} />
      <AssetKpis summary={summary} reuse={reuse} />
      <AssetsOverTimeCard query={timeseries} mode={params.mode} onMode={(mode) => setParams({ mode })} />
      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-[1.5fr_1fr]">
        <CreationCard query={byCreator} />
        <VelocityCard query={velocity} sprintDays={params.sprintDays} onSprintDays={(sprintDays) => setParams({ sprintDays })} />
      </div>
      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-[1fr_1.35fr]">
        <ReuseCard query={reuse} />
        <MaintenanceCard query={maintenance} />
      </div>
      <StaleCard query={stale} params={params} days={staleDays} settingsDays={settingsDays} onParams={setParams} />
    </div>
  );
}
