import React, { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "./Button";

const PAGE_SIZE = 12;

export function useTablePage<T>(rows: readonly T[]) {
  const [selected, setPage] = useState(0);
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const page = Math.min(selected, pageCount - 1);
  return {
    rows: rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE),
    page, pageCount, total: rows.length, setPage,
  };
}

export function TablePager({ page, pageCount, total, setPage }: Omit<ReturnType<typeof useTablePage>, "rows">) {
  if (pageCount < 2) return null;
  return (
    <nav className="pg-table-pager" aria-label="Table pagination">
      <span className="pg-body-sm pg-muted">
        {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, total)} of {total}
      </span>
      <div className="pg-pager">
        <Button size="compact" variant="ghost" aria-label="Previous page" disabled={page === 0} onClick={() => setPage(page - 1)}>
          <ChevronLeft size={16} strokeWidth={1.5} aria-hidden="true" />
        </Button>
        <span className="pg-code-sm">{page + 1}/{pageCount}</span>
        <Button size="compact" variant="ghost" aria-label="Next page" disabled={page >= pageCount - 1} onClick={() => setPage(page + 1)}>
          <ChevronRight size={16} strokeWidth={1.5} aria-hidden="true" />
        </Button>
      </div>
    </nav>
  );
}
