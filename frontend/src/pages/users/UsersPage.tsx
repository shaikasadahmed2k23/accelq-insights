import { useLocation, useNavigate } from "react-router-dom";

import { useActiveUsers, useDormantUsers, useLeaderboard, useUserHeatmap, useUsersSummary } from "../../api/queries";
import { SourceBanner } from "../../components/SourceBanner";
import { writeFilters } from "../../filters/filters";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { ActiveUsersCard, DormantCard, HeatmapCard, LeaderboardCard, UsersKpis } from "./UsersCards";
import { useUsersParams } from "./params";

/** "Are we getting value from the licences we pay for?" */
export function UsersPage() {
  const { filters } = useFilters();
  const [params, setParams] = useUsersParams();
  const navigate = useNavigate();
  const { search } = useLocation();

  const summary = useUsersSummary(filters, params.dormantDays);
  const active = useActiveUsers(filters);
  const heatmap = useUserHeatmap(filters, params.activity);
  const leaderboard = useLeaderboard(filters);
  const dormant = useDormantUsers(filters, params.dormantDays, params.neverActive);
  const metas = [summary.data?.meta, active.data?.meta, heatmap.data?.meta, leaderboard.data?.meta];
  useReportPageMeta(metas);

  const openUser = (userId: number, projectId?: number) => {
    const next =
      projectId === undefined
        ? new URLSearchParams(search)
        : writeFilters({ ...filters, project_ids: [projectId] }, new URLSearchParams(search));
    navigate({ pathname: `/users/${userId}`, search: next.toString() });
  };

  return (
    <div className="space-y-3">
      <SourceBanner metas={metas} />
      <UsersKpis query={summary} />
      <ActiveUsersCard query={active} />
      <HeatmapCard
        query={heatmap}
        activity={params.activity}
        onActivity={(activity) => setParams({ activity })}
        onCell={(userId, projectId) => openUser(userId, projectId)}
      />
      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-[1.25fr_1fr]">
        <LeaderboardCard query={leaderboard} onOpen={(id) => openUser(id)} />
        <DormantCard
          query={dormant}
          days={params.dormantDays}
          neverActive={params.neverActive}
          onDays={(dormantDays) => setParams({ dormantDays })}
          onNeverActive={(neverActive) => setParams({ neverActive })}
          onOpen={(id) => openUser(id)}
        />
      </div>
    </div>
  );
}
