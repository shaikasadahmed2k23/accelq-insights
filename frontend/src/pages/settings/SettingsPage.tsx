import { Search } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

import { ApiError } from "../../api/client";
import { useAppSettings, useFilterOptions, useSetJobRegression, useSyncStatus, useUpdateSettings } from "../../api/queries";
import type { AppSettings, AppSettingsUpdate, JobOption } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Card, StateBody } from "../../components/Card";
import { NumberField } from "../../components/NumberField";
import { Skeleton } from "../../components/Skeleton";
import { useFilters } from "../../filters/useFilters";
import { cardState, type CardState } from "../../lib/cardState";
import { formatDateTime, formatRelative, humanize } from "../../lib/format";
import { useToast } from "../../lib/toast";
import { useNow } from "../../lib/useNow";

type NumericKey = Exclude<keyof AppSettings, "build_version_param_key">;

type FieldSpec = {
  key: NumericKey;
  label: string;
  min: number;
  max: number;
  integer: boolean;
  suffix?: string;
  validate?: (value: number, draft: Record<NumericKey, number>) => string | null;
};

const FLAKINESS_FIELDS: FieldSpec[] = [
  {
    key: "flaky_min_runs",
    label: "Min runs",
    min: 2,
    max: 1000,
    integer: true,
    suffix: "runs",
    validate: (v, d) => (v > d.flaky_last_n_runs ? "Can't exceed Last N runs" : null),
  },
  { key: "flaky_threshold_pct", label: "Flakiness threshold", min: 0, max: 100, integer: false, suffix: "%" },
  {
    key: "flaky_last_n_runs",
    label: "Last N runs",
    min: 2,
    max: 500,
    integer: true,
    suffix: "runs",
    validate: (v, d) => (v < d.flaky_min_runs ? "Must be ≥ Min runs" : null),
  },
  { key: "outage_fail_threshold_pct", label: "Outage threshold", min: 0, max: 100, integer: false, suffix: "% failed" },
];
const ASSET_FIELDS: FieldSpec[] = [{ key: "stale_asset_days", label: "Stale after", min: 1, max: 3650, integer: true, suffix: "days" }];
const SYNC_FIELDS: FieldSpec[] = [{ key: "sync_interval_minutes", label: "Sync every", min: 5, max: 1440, integer: true, suffix: "minutes" }];

function numeric(s: AppSettings): Record<NumericKey, number> {
  return {
    stale_asset_days: s.stale_asset_days,
    flaky_min_runs: s.flaky_min_runs,
    flaky_threshold_pct: s.flaky_threshold_pct,
    flaky_last_n_runs: s.flaky_last_n_runs,
    outage_fail_threshold_pct: s.outage_fail_threshold_pct,
    sync_interval_minutes: s.sync_interval_minutes,
  };
}

function SectionHeader({ title, description, id }: { title: string; description: ReactNode; id?: string }) {
  return (
    <header className="mb-3">
      <h2 id={id} className="text-[15px] font-semibold leading-6 text-text">
        {title}
      </h2>
      <p className="text-[13px] text-muted">{description}</p>
    </header>
  );
}

type SettingsFormProps = {
  title: string;
  description: ReactNode;
  fields: FieldSpec[];
  settings: AppSettings | undefined;
  state: CardState;
  tenantId: number | null;
  children?: ReactNode;
  testId: string;
};

/** One card of numeric settings with its own Save (PUT /api/settings with only these fields). */
function SettingsForm({ title, description, fields, settings, state, tenantId, children, testId }: SettingsFormProps) {
  const toast = useToast();
  const mutation = useUpdateSettings(tenantId);
  const saved = useMemo(() => (settings ? numeric(settings) : null), [settings]);
  const [draft, setDraft] = useState<Record<NumericKey, number> | null>(saved);
  const [invalid, setInvalid] = useState<ReadonlySet<NumericKey>>(new Set());
  useEffect(() => setDraft(saved), [saved]);

  const validity = useMemo(
    () =>
      Object.fromEntries(
        fields.map((f) => [
          f.key,
          (ok: boolean) =>
            setInvalid((cur) => {
              if (ok === !cur.has(f.key)) return cur;
              const next = new Set(cur);
              if (ok) next.delete(f.key);
              else next.add(f.key);
              return next;
            }),
        ]),
      ) as Record<NumericKey, (ok: boolean) => void>,
    [fields],
  );

  const dirty = draft !== null && saved !== null && fields.some((f) => draft[f.key] !== saved[f.key]);
  const errorText = mutation.error instanceof ApiError ? mutation.error.message : mutation.error ? "Couldn't save" : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!draft || invalid.size > 0 || !dirty) return;
    const body: AppSettingsUpdate = Object.fromEntries(fields.map((f) => [f.key, draft[f.key]]));
    mutation.mutate(body, { onSuccess: () => toast(`${title} settings saved`) });
  };

  return (
    <Card>
      <form onSubmit={submit} data-testid={testId} noValidate>
        <SectionHeader title={title} description={description} />
        <StateBody state={state} skeleton={<Skeleton className="h-14 w-full" />}>
          {() =>
            draft && (
              <div className="flex flex-wrap items-start gap-x-5">
                {fields.map((f) => (
                  <NumberField
                    key={f.key}
                    label={f.label}
                    value={draft[f.key]}
                    min={f.min}
                    max={f.max}
                    integer={f.integer}
                    step={f.integer ? 1 : 0.5}
                    suffix={f.suffix}
                    commit="change"
                    validate={f.validate ? (v) => f.validate?.(v, draft) ?? null : undefined}
                    onCommit={(v) => setDraft((d) => (d ? { ...d, [f.key]: v } : d))}
                    onValidity={validity[f.key]}
                    width={84}
                  />
                ))}
              </div>
            )
          }
        </StateBody>
        {children}
        <div className="mt-2 flex items-center justify-end gap-3 border-t border-border pt-3">
          {errorText && (
            <span role="alert" className="text-[13px] text-fail">
              {errorText}
            </span>
          )}
          {dirty && !errorText && <span className="text-[13px] text-muted">Unsaved changes</span>}
          <button
            type="submit"
            disabled={!dirty || invalid.size > 0 || mutation.isPending}
            className="inline-flex h-9 items-center rounded bg-accent px-4 text-[14px] font-medium text-white hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-neutral-soft disabled:text-muted"
          >
            {mutation.isPending ? "Saving…" : "Save"}
          </button>
        </div>
      </form>
    </Card>
  );
}

function SyncStatusLine({ tenantId }: { tenantId: number | null }) {
  const status = useSyncStatus();
  const options = useFilterOptions(tenantId);
  const now = useNow();
  const id = tenantId ?? options.data?.meta.filters_applied.tenant_id;
  const tenant = status.data?.find((t) => t.tenant_id === id);
  const isDemo = options.data?.meta.data_source === "demo";

  let body: ReactNode;
  if (status.isPending || options.isPending) body = "Checking…";
  else if (status.isError) body = "Sync status unavailable";
  else if (!tenant) body = isDemo ? "Demo tenant: generated data, not synced from ACCELQ" : "Not synced yet";
  else {
    body = (
      <>
        {tenant.last_synced_at ? `Last synced ${formatRelative(tenant.last_synced_at, now)} (${formatDateTime(tenant.last_synced_at)})` : "Never synced"}
        {tenant.last_status && <> · Last run {humanize(tenant.last_status)}</>}
        {tenant.next_sync_at && <> · Next sync {formatDateTime(tenant.next_sync_at)}</>}
        {tenant.last_error && <span className="block text-fail">{tenant.last_error}</span>}
      </>
    );
  }
  return (
    <dl className="mt-1 rounded border border-border bg-bg px-3 py-2 text-[13px]">
      <dt className="text-2xs font-semibold uppercase tracking-wide text-muted">Last sync</dt>
      <dd className="text-text" data-testid="sync-status">
        {body}
      </dd>
    </dl>
  );
}

function RegressionJobs({ tenantId }: { tenantId: number | null }) {
  const toast = useToast();
  const options = useFilterOptions(tenantId);
  const mutation = useSetJobRegression(tenantId);
  const [query, setQuery] = useState("");
  const { hash } = useLocation();

  const projects = options.data?.data.projects ?? [];
  const jobs = options.data?.data.jobs ?? [];
  const nominated = jobs.filter((j) => j.is_regression).length;
  const needle = query.trim().toLowerCase();
  const groups = projects
    .map((p) => ({
      project: p,
      jobs: jobs.filter(
        (j) => j.project_id === p.id && (!needle || j.name.toLowerCase().includes(needle) || p.name.toLowerCase().includes(needle)),
      ),
    }))
    .filter((g) => g.jobs.length > 0);
  const state = cardState(options, jobs.length === 0 && "No jobs have been synced yet.");

  // /settings#regression (from the Regression page) lands here once the list has rendered.
  const ready = options.isSuccess;
  useEffect(() => {
    if (ready && hash === "#regression") document.getElementById("regression")?.scrollIntoView({ block: "start" });
  }, [ready, hash]);

  const toggle = (job: JobOption, value: boolean) =>
    mutation.mutate(
      { jobId: job.id, isRegression: value },
      {
        onSuccess: () => toast(value ? `“${job.name}” nominated as regression` : `“${job.name}” no longer counts as regression`),
        onError: () => toast(`Couldn't update “${job.name}”`),
      },
    );

  return (
    <Card>
      <div id="regression" className="scroll-mt-4" data-testid="regression-jobs">
        <SectionHeader
          title="Regression jobs"
          description={
            <>
              The client nominates which jobs count as full regression. The tool never guesses.{" "}
              <span className="block text-text">{nominated} nominated</span>
            </>
          }
        />
        <label className="relative mb-3 block">
          <span className="sr-only">Search jobs</span>
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted" aria-hidden />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search jobs or projects"
            className="h-9 w-full rounded border border-border bg-surface pl-8 pr-2.5 text-[14px] text-text outline-none focus:border-accent"
          />
        </label>
        <StateBody
          state={state}
          skeleton={
            <div className="space-y-2">
              {[0, 1, 2, 3, 4].map((i) => (
                <Skeleton key={i} className="h-5 w-full" />
              ))}
            </div>
          }
        >
          {() =>
            groups.length === 0 ? (
              <p className="py-4 text-center text-[13px] text-muted">No jobs match “{query}”.</p>
            ) : (
              <div className="space-y-3">
                {groups.map((g) => (
                  <fieldset key={g.project.id}>
                    <legend className="mb-1 text-2xs font-semibold uppercase tracking-wide text-muted">{g.project.name}</legend>
                    <ul className="divide-y divide-border rounded border border-border">
                      {g.jobs.map((j) => {
                        const busy = mutation.isPending && mutation.variables.jobId === j.id;
                        return (
                          <li key={j.id}>
                            <label className="flex cursor-pointer items-center gap-2.5 px-3 py-2 text-[14px] hover:bg-subtle">
                              <input
                                type="checkbox"
                                checked={j.is_regression}
                                disabled={busy}
                                onChange={(e) => toggle(j, e.target.checked)}
                                data-job-id={j.id}
                                className="h-4 w-4 accent-[var(--accent)]"
                              />
                              <span className="min-w-0 flex-1 truncate text-text">{j.name}</span>
                              {j.test_type && <Badge>{humanize(j.test_type)}</Badge>}
                            </label>
                          </li>
                        );
                      })}
                    </ul>
                  </fieldset>
                ))}
              </div>
            )
          }
        </StateBody>
      </div>
    </Card>
  );
}

export function SettingsPage() {
  const { filters } = useFilters();
  const query = useAppSettings(filters.tenant_id);
  const settings = query.data?.data;
  const state = cardState(query, false);
  const props = { settings, state, tenantId: filters.tenant_id };

  return (
    <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-2">
      <div className="space-y-3">
        <SettingsForm
          {...props}
          testId="settings-flakiness"
          title="Flakiness"
          description="Defaults for the Flakiness page. Each can be overridden on the page without changing these."
          fields={FLAKINESS_FIELDS}
        />
        <SettingsForm
          {...props}
          testId="settings-assets"
          title="Assets"
          description="An asset not modified for this long counts as stale."
          fields={ASSET_FIELDS}
        />
        <SettingsForm
          {...props}
          testId="settings-sync"
          title="Sync"
          description="How often the collector pulls new data from ACCELQ."
          fields={SYNC_FIELDS}
        >
          <SyncStatusLine tenantId={filters.tenant_id} />
        </SettingsForm>
      </div>
      <RegressionJobs tenantId={filters.tenant_id} />
    </div>
  );
}
