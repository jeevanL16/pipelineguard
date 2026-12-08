import React, { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "./Button";

export function useTablePage<T>(rows: readonly T[], pageSize = 12) {
  const [selected, setPage] = useState(0);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const page = Math.min(selected, pageCount - 1);
  return {
    rows: rows.slice(page * pageSize, (page + 1) * pageSize),
    page, pageCount, pageSize, total: rows.length, setPage,
  };
}

export function TablePager({ page, pageCount, pageSize, total, setPage }: Omit<ReturnType<typeof useTablePage>, "rows">) {
  if (pageCount < 2) return null;
  return (
    <nav className="pg-table-pager" aria-label="Table pagination">
      <span className="pg-body-sm pg-muted">
        {page * pageSize + 1}–{Math.min((page + 1) * pageSize, total)} of {total}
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
