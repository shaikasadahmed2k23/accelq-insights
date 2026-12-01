/** Options and chip labels for the dimension filters, built from GET /api/meta/filters. */
import type { FilterOptions } from "../api/types";
import type { SelectOption } from "../components/MultiSelect";
import { humanize } from "../lib/format";
import type { DimensionKey, Filters } from "./filters";

export type Chip = { id: string; param: DimensionKey; label: string; remove: (f: Filters) => Partial<Filters> };

const BROWSER = "browser:";
const OS = "os:";

export function projectOptions(options: FilterOptions | undefined): SelectOption[] {
  return (options?.projects ?? []).map((p) => ({ value: String(p.id), label: p.name }));
}

/** Jobs grouped by project; limited to the selected projects when any are selected. */
export function jobOptions(options: FilterOptions | undefined, projectIds: readonly number[]): SelectOption[] {
  if (!options) return [];
  const projects = new Map(options.projects.map((p) => [p.id, p.name]));
  return options.jobs
    .filter((j) => projectIds.length === 0 || projectIds.includes(j.project_id))
    .map((j) => {
      const project = projects.get(j.project_id) ?? `Project ${j.project_id}`;
      const prefix = `${project} - `;
      return { value: String(j.id), label: j.name.startsWith(prefix) ? j.name.slice(prefix.length) : j.name, group: project };
    })
    .sort((a, b) => a.group.localeCompare(b.group) || a.label.localeCompare(b.label));
}

export function environmentOptions(options: FilterOptions | undefined): SelectOption[] {
  return (options?.environments ?? []).map((e) => ({ value: e, label: humanize(e) }));
}

/** Browser and OS share one dropdown; values are prefixed to keep them apart. */
export function browserOsOptions(options: FilterOptions | undefined): SelectOption[] {
  return [
    ...(options?.browsers ?? []).map((b) => ({ value: BROWSER + b, label: humanize(b), group: "Browser" })),
    ...(options?.os ?? []).map((o) => ({ value: OS + o, label: humanize(o), group: "OS" })),
  ];
}

export function browserOsValues(f: Filters): string[] {
  return [...f.browsers.map((b) => BROWSER + b), ...f.os.map((o) => OS + o)];
}

export function splitBrowserOs(values: readonly string[]): Pick<Filters, "browsers" | "os"> {
  return {
    browsers: values.filter((v) => v.startsWith(BROWSER)).map((v) => v.slice(BROWSER.length)),
    os: values.filter((v) => v.startsWith(OS)).map((v) => v.slice(OS.length)),
  };
}

/** One removable chip per selected value, in filter-bar order. */
export function filterChips(f: Filters, options: FilterOptions | undefined): Chip[] {
  const projectName = new Map(options?.projects.map((p) => [p.id, p.name]));
  const jobName = new Map(jobOptions(options, []).map((j) => [Number(j.value), `${j.group ?? ""} · ${j.label}`]));
  return [
    ...f.project_ids.map((id) => ({
      id: `p${id}`,
      param: "project_ids" as const,
      label: projectName.get(id) ?? `Project #${id}`,
      remove: (cur: Filters) => ({ project_ids: cur.project_ids.filter((v) => v !== id) }),
    })),
    ...f.job_ids.map((id) => ({
      id: `j${id}`,
      param: "job_ids" as const,
      label: jobName.get(id) ?? `Job #${id}`,
      remove: (cur: Filters) => ({ job_ids: cur.job_ids.filter((v) => v !== id) }),
    })),
    ...f.environments.map((e) => ({
      id: `e${e}`,
      param: "environments" as const,
      label: humanize(e),
      remove: (cur: Filters) => ({ environments: cur.environments.filter((v) => v !== e) }),
    })),
    ...f.browsers.map((b) => ({
      id: `b${b}`,
      param: "browsers" as const,
      label: humanize(b),
      remove: (cur: Filters) => ({ browsers: cur.browsers.filter((v) => v !== b) }),
    })),
    ...f.os.map((o) => ({
      id: `o${o}`,
      param: "os" as const,
      label: humanize(o),
      remove: (cur: Filters) => ({ os: cur.os.filter((v) => v !== o) }),
    })),
  ];
}
