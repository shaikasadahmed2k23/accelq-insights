import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { Fragment, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";

import type { CardState } from "../lib/cardState";
import { Card, StateBody } from "./Card";
import { Skeleton } from "./Skeleton";

export type SortValue = number | string | null;

export type Column<T> = {
  key: string;
  header: ReactNode;
  /** Columns with the same consecutive group share a group header ("Last run", "All-time"). */
  group?: string;
  align?: "left" | "right";
  width?: string;
  render: (row: T) => ReactNode;
  /** Makes the column sortable on the client. Nulls always sort last. */
  sortValue?: (row: T) => SortValue;
  /** Makes the column sortable on the server (controlled `sort`); the column key is the sort key. */
  sortable?: boolean;
  /** Cell content for the pinned total row. */
  total?: ReactNode;
};

export type Sort = { key: string; dir: "asc" | "desc" };

type DataTableProps<T> = {
  columns: Column<T>[];
  rows: readonly T[];
  rowKey: (row: T) => string | number;
  state: CardState;
  caption: string;
  /** Card heading above the table, with optional controls on the right. */
  title?: string;
  actions?: ReactNode;
  /** Below the table (pagination); shown once the table has data. */
  footer?: ReactNode;
  /** Initial client-side sort. */
  defaultSort?: Sort;
  /** Controlled (server-side) sort: rows are rendered in the order given. */
  sort?: Sort;
  onSortChange?: (sort: Sort) => void;
  onRowClick?: (row: T) => void;
  rowLabel?: (row: T) => string;
  /** Rows nested under a row (retries under their test); rendered indented, not sorted. */
  subRows?: (row: T) => readonly T[];
  /** Label for the first cell of the total row; omit for no total row. */
  totalLabel?: string;
  skeletonRows?: number;
  /** Smaller text and padding for wide tables. */
  dense?: boolean;
  id?: string;
};

function compare(a: SortValue, b: SortValue): number {
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b));
}

type HeaderGroup = { label: string; span: number };

function headerGroups<T>(columns: Column<T>[]): HeaderGroup[] | null {
  if (!columns.some((c) => c.group)) return null;
  const groups: HeaderGroup[] = [];
  for (const column of columns) {
    const label = column.group ?? "";
    const last = groups.at(-1);
    if (last && last.label === label && label !== "") last.span += 1;
    else groups.push({ label, span: 1 });
  }
  return groups;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  state,
  caption,
  title,
  actions,
  footer,
  defaultSort,
  sort: controlledSort,
  onSortChange,
  onRowClick,
  rowLabel,
  subRows,
  totalLabel,
  skeletonRows = 4,
  dense = false,
  id,
}: DataTableProps<T>) {
  const [localSort, setLocalSort] = useState<Sort | undefined>(defaultSort);
  const controlled = onSortChange !== undefined;
  const sort = controlled ? controlledSort : localSort;
  const groups = headerGroups(columns);

  const sorted = useMemo(() => {
    if (controlled) return rows;
    const column = sort && columns.find((c) => c.key === sort.key);
    const getValue = column?.sortValue;
    if (!sort || !getValue) return rows;
    const factor = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const va = getValue(a);
      const vb = getValue(b);
      if (va === null || vb === null) return compare(va, vb); // nulls last in both directions
      return factor * compare(va, vb);
    });
  }, [rows, sort, columns, controlled]);

  const toggleSort = (key: string) => {
    const next: Sort =
      sort?.key === key ? { key, dir: sort.dir === "desc" ? "asc" : "desc" } : { key, dir: key === columns[0]?.key ? "asc" : "desc" };
    if (controlled) onSortChange(next);
    else setLocalSort(next);
  };

  const alignClass = (c: Column<T>) => (c.align === "right" ? "text-right" : "text-left");
  const cellPad = dense ? "px-2.5 first:pl-4 last:pr-4" : "px-4 first:pl-4 last:pr-4";

  const onRowKey = (event: KeyboardEvent, row: T) => {
    if (onRowClick && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      onRowClick(row);
    }
  };

  const renderRow = (row: T, nested: boolean) => (
    <tr
      key={`${nested ? "sub-" : ""}${rowKey(row)}`}
      onClick={onRowClick ? () => onRowClick(row) : undefined}
      onKeyDown={onRowClick ? (e) => onRowKey(e, row) : undefined}
      tabIndex={onRowClick ? 0 : undefined}
      aria-label={rowLabel?.(row)}
      data-nested={nested || undefined}
      className={`border-b border-border align-top ${nested ? "bg-bg text-muted" : ""} ${
        onRowClick ? "cursor-pointer hover:bg-subtle focus-visible:bg-subtle" : ""
      }`}
    >
      {columns.map((c, i) => (
        <td key={c.key} className={`${cellPad} py-2.5 ${alignClass(c)} ${nested && i === 0 ? "!pl-9" : ""}`}>
          {c.render(row)}
        </td>
      ))}
    </tr>
  );

  return (
    <Card padded={false} className="overflow-hidden">
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
          {title && <h2 className="text-[15px] font-semibold leading-6 text-text">{title}</h2>}
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="overflow-x-auto">
        <table id={id} className={`w-full border-collapse ${dense ? "text-[13px]" : "text-[14px]"}`}>
          <caption className="sr-only">{caption}</caption>
          <colgroup>
            {columns.map((c) => (
              <col key={c.key} style={c.width ? { width: c.width } : undefined} />
            ))}
          </colgroup>
          <thead className={`bg-bg ${title || actions ? "border-t border-border" : ""}`}>
            {groups && (
              <tr>
                {groups.map((g, i) => (
                  <th
                    key={i}
                    colSpan={g.span}
                    scope="colgroup"
                    className={`${cellPad} pt-2 text-left text-2xs font-semibold uppercase tracking-wide text-muted`}
                  >
                    {g.label && <span className="block border-b border-border pb-1">{g.label}</span>}
                  </th>
                ))}
              </tr>
            )}
            <tr className="border-b border-border">
              {columns.map((c) => {
                const active = sort?.key === c.key;
                const ariaSort = active ? (sort.dir === "asc" ? "ascending" : "descending") : undefined;
                const Icon = active ? (sort.dir === "asc" ? ArrowUp : ArrowDown) : ArrowUpDown;
                const sortable = controlled ? c.sortable : c.sortValue !== undefined;
                return (
                  <th
                    key={c.key}
                    scope="col"
                    aria-sort={ariaSort}
                    className={`${cellPad} whitespace-nowrap py-2.5 font-semibold text-text ${alignClass(c)}`}
                  >
                    {sortable ? (
                      <button
                        type="button"
                        onClick={() => toggleSort(c.key)}
                        className={`group inline-flex items-center gap-1 ${c.align === "right" ? "flex-row-reverse" : ""}`}
                      >
                        {c.header}
                        <Icon
                          aria-hidden
                          className={`h-3.5 w-3.5 ${active ? "text-text" : "text-neutral opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100"}`}
                        />
                      </button>
                    ) : (
                      c.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {state.status === "ready" ? (
              <>
                {sorted.map((row) => (
                  <Fragment key={rowKey(row)}>
                    {renderRow(row, false)}
                    {subRows?.(row).map((sub) => renderRow(sub, true))}
                  </Fragment>
                ))}
                {totalLabel && (
                  <tr data-total-row className="bg-bg font-semibold">
                    {columns.map((c, i) => (
                      <td key={c.key} className={`${cellPad} py-2.5 ${alignClass(c)}`}>
                        {i === 0 ? totalLabel : c.total}
                      </td>
                    ))}
                  </tr>
                )}
              </>
            ) : state.status === "loading" ? (
              Array.from({ length: skeletonRows }, (_, i) => (
                <tr key={i} className="border-b border-border last:border-b-0">
                  {columns.map((c) => (
                    <td key={c.key} className={`${cellPad} py-3`}>
                      <Skeleton className={`h-3.5 ${c.align === "right" ? "ml-auto w-12" : "w-24"}`} />
                    </td>
                  ))}
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={columns.length}>
                  <StateBody state={state} skeleton={null}>
                    {() => <Fragment />}
                  </StateBody>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {footer && state.status === "ready" && <div className="border-t border-border px-4 py-2.5">{footer}</div>}
    </Card>
  );
}
