import type { useExecutionsSummary } from "../../api/queries";
import type { ExecutionSummary } from "../../api/types";
import { KpiDelta as Delta, KpiNote as Note, KpiValue as Value } from "../../components/Kpi";
import { MetricCard } from "../../components/MetricCard";
import { cardState } from "../../lib/cardState";
import { formatCount, formatPct, formatPts, formatSigned, previousLabel } from "../../lib/format";

/** "previous 30d": length of the comparison period from the dates the API used. */
function againstLabel(summary: ExecutionSummary): string {
  return previousLabel(summary.previous_period ?? summary.period);
}

export function KpiRow({ query }: { query: ReturnType<typeof useExecutionsSummary> }) {
  const summary = query.data?.data;
  const state = cardState(query, false);
  const cur = summary?.current;
  const delta = summary?.delta ?? null;
  const against = summary ? againstLabel(summary) : "";

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="kpis">
      <MetricCard title="Runs" state={state}>
        {() =>
          cur && (
            <>
              <Value>
                <span data-kpi="runs">{formatCount(cur.runs)}</span>
              </Value>
              {delta ? (
                <Delta text={`${formatSigned(delta.runs)} runs`} change={delta.runs} direction="ambiguous" against={against} />
              ) : (
                <Note>Executions started in the period</Note>
              )}
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Tests executed" state={state}>
        {() =>
          cur && (
            <>
              <Value>{formatCount(cur.tests_executed)}</Value>
              {delta ? (
                <Delta
                  text={`${formatSigned(delta.tests_executed)} tests`}
                  change={delta.tests_executed}
                  direction="ambiguous"
                  against={against}
                />
              ) : (
                <Note>
                  {formatCount(cur.pass_count)} passed · {formatCount(cur.fail_count)} failed
                </Note>
              )}
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Pass rate" state={state}>
        {() =>
          cur && (
            <>
              <Value>{formatPct(cur.pass_rate)}</Value>
              {delta && delta.pass_rate_pts !== null ? (
                <Delta text={formatPts(delta.pass_rate_pts)} change={delta.pass_rate_pts} direction="higher-is-better" against={against} />
              ) : (
                <Note>
                  {formatCount(cur.pass_count)} of {formatCount(cur.tests_executed)} tests passed
                </Note>
              )}
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Failed runs" state={state}>
        {() =>
          cur && (
            <>
              <Value>{formatCount(cur.failed_runs)}</Value>
              {delta ? (
                <Delta
                  text={`${formatSigned(delta.failed_runs)} failed runs`}
                  change={delta.failed_runs}
                  direction="lower-is-better"
                  against={against}
                />
              ) : (
                <Note>{cur.runs > 0 ? `${formatPct((100 * cur.failed_runs) / cur.runs)} of runs` : "No runs"}</Note>
              )}
            </>
          )
        }
      </MetricCard>
    </div>
  );
}
