import { ChevronLeft, ChevronRight } from "lucide-react";

import { formatExact } from "../lib/format";

type PaginationProps = { page: number; pageSize: number; total: number; onPage: (page: number) => void; noun?: string };

/** "1–50 of 1,234 runs" with previous / next. */
export function Pagination({ page, pageSize, total, onPage, noun = "rows" }: PaginationProps) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(total, page * pageSize);
  const button = "inline-flex h-8 items-center gap-1 rounded border border-border bg-surface px-2.5 text-[13px] font-medium text-text hover:bg-subtle disabled:cursor-not-allowed disabled:text-neutral disabled:hover:bg-surface";
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-3 text-[13px] text-muted">
      <span>
        {formatExact(first)}–{formatExact(last)} of {formatExact(total)} {noun}
      </span>
      <span className="flex items-center gap-2">
        <span>
          Page {formatExact(page)} of {formatExact(pages)}
        </span>
        <button type="button" className={button} disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft className="h-4 w-4" aria-hidden />
          Previous
        </button>
        <button type="button" className={button} disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
          <ChevronRight className="h-4 w-4" aria-hidden />
        </button>
      </span>
    </nav>
  );
}
