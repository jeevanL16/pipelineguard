import React, { useMemo, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { flexRender, type SortingState } from "@tanstack/react-table";
import {
  getCoreRowModel,
  getSortedRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { TablePager, useTablePage } from "../../ui/TablePager";
import { Badge, EmptyState, ErrorPanel, MonoChip, Panel, Skeleton } from "../../ui";
import { getSeverityMeta } from "../../rules/severity";
import { ApiError, type ApiPipelineRun } from "../../services/api";
import { usePipelinesQuery, useRunsQuery } from "../pipelines/queries";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import { formatIsoDateTime, formatRelativeTimeAgo } from "../findings/utils";

function formatDuration(start?: string | null, end?: string | null): string {
  if (!start || !end) return "In progress";
  const ms = Date.parse(end) - Date.parse(start);
  if (Number.isNaN(ms) || ms < 0) return "—";
  const sec = Math.round(ms / 1000);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}m ${rem}s`;
}

function getRunEdgeVar(status?: string | null): string {
  const st = (status || "").toUpperCase();
  if (st === "SUCCESS" || st === "COMPLETED") return getSeverityMeta("PASS").fgVar;
  if (st === "FAILED") return getSeverityMeta("CRITICAL").fgVar;
  return getSeverityMeta("INFO").fgVar;
}

function RunStatusBadge({ status }: { status?: string | null }) {
  const st = (status || "").toUpperCase();
  if (st === "SUCCESS" || st === "COMPLETED") {
    return <Badge severity="PASS" label="Passed" />;
  }
  if (st === "FAILED") {
    return <Badge severity="CRITICAL" label="Failed" />;
  }
  return <Badge severity="INFO" label={status || "Running"} />;
}

export function RunsPage() {
  const { selectedPipelineId } = useOutletContext<DashboardOutletContext>();
  const runsQuery = useRunsQuery(selectedPipelineId);
  const pipelinesQuery = usePipelinesQuery();
  const [sorting, setSorting] = useState<SortingState>([]);

  const pipelineById = useMemo(() => {
    const map = new Map<number, string>();
    for (const p of pipelinesQuery.data ?? []) {
      map.set(p.id, p.pipeline_id);
    }
    return map;
  }, [pipelinesQuery.data]);

  const columns = useMemo<LegacyColumnDef<ApiPipelineRun>[]>(
    () => [
      {
        id: "run_id",
        header: "Run",
        accessorKey: "run_id",
        cell: ({ row }) => {
          const r = row.original;
          const pipeName = pipelineById.get(r.pipeline_id) ?? `pipeline #${r.pipeline_id}`;
          return (
            <div className="flex items-center gap-3">
              <span
                aria-hidden="true"
                className="w-[3px] h-9 rounded-[1.5px] shrink-0"
                style={{ backgroundColor: getRunEdgeVar(r.status) }}
              />
              <div className="space-y-0.5 min-w-0">
                <div className="flex items-center gap-1.5 text-[14px] font-semibold text-[var(--pg-text)] pg-mono">
                  <span>{r.run_id}</span>
                  {r.is_demo && (
                    <span className="px-1.5 py-0 rounded-[3px] border border-[var(--pg-line-strong)] bg-[var(--pg-raised)] text-[12px] font-sans font-medium text-[var(--pg-text-muted)]">
                      Demo
                    </span>
                  )}
                </div>
                <div className="text-[12px] text-[var(--pg-text-muted)] pg-mono">
                  {r.branch || "main"}
                  {r.risk_score != null ? ` · Risk ${r.risk_score}/100` : ""}
                </div>
              </div>
              <span className="sr-only">{pipeName}</span>
            </div>
          );
        },
      },
      {
        id: "pipeline_id",
        header: "Pipeline",
        accessorFn: (row) => pipelineById.get(row.pipeline_id) ?? `id:${row.pipeline_id}`,
        cell: ({ row }) => {
          const name = pipelineById.get(row.original.pipeline_id) ?? `pipeline #${row.original.pipeline_id}`;
          return <MonoChip title={name}>{name}</MonoChip>;
        },
      },
      {
        id: "status",
        header: "Outcome",
        accessorKey: "status",
        cell: ({ row }) => <RunStatusBadge status={row.original.status} />,
      },
      {
        id: "duration",
        header: "Duration",
        accessorFn: (row) => formatDuration(row.started_at, row.completed_at),
        cell: ({ row }) => (
          <div className="text-right pg-data-md text-[var(--pg-text)] pg-tnum whitespace-nowrap">
            {formatDuration(row.original.started_at, row.original.completed_at)}
          </div>
        ),
      },
      {
        id: "started_at",
        header: "Started",
        accessorFn: (row) => row.started_at || row.created_at,
        cell: ({ row }) => {
          const ts = row.original.started_at || row.original.created_at;
          return (
            <div
              title={formatIsoDateTime(ts)}
              className="text-right text-[13px] text-[var(--pg-text-muted)] pg-tnum whitespace-nowrap"
            >
              {formatRelativeTimeAgo(ts)}
            </div>
          );
        },
      },
    ],
    [pipelineById]
  );

  const table = useLegacyTable({
    data: runsQuery.data ?? [],
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  const { rows, ...pager } = useTablePage(table.getRowModel().rows);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        {!runsQuery.isLoading && (
          <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum">
            {pager.total} runs
          </span>
        )}
      </div>

      {runsQuery.isError && (
        <ErrorPanel
          message={runsQuery.error instanceof Error ? runsQuery.error.message : "Failed to load runs."}
          requestId={runsQuery.error instanceof ApiError ? runsQuery.error.requestId : null}
          onRetry={() => runsQuery.refetch()}
        />
      )}

      {!runsQuery.isLoading && rows.length === 0 ? (
        <EmptyState
          title="No runs recorded"
          description="Pipeline executions appear here once CI workflows report run telemetry."
        />
      ) : (
        <Panel padding="none" className="overflow-hidden">
          {/* Narrow screens (< 768px) */}
          <ul className="md:hidden m-0 p-0 list-none divide-y divide-[var(--pg-line)]">
            {runsQuery.isLoading ? (
              <li className="p-4 space-y-3">
                {[1, 2, 3].map((i) => (
                  <Skeleton key={i} width="100%" height="52px" />
                ))}
              </li>
            ) : (
              rows.map((row) => {
                const r = row.original;
                const pipeName = pipelineById.get(r.pipeline_id) ?? `pipeline #${r.pipeline_id}`;
                const ts = r.started_at || r.created_at;
                return (
                  <li key={row.id} className="p-4 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <span
                        aria-hidden="true"
                        className="w-[3px] h-10 rounded-[1.5px] shrink-0"
                        style={{ backgroundColor: getRunEdgeVar(r.status) }}
                      />
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[15px] font-semibold text-[var(--pg-text)] pg-mono">
                            {r.run_id}
                          </span>
                          <RunStatusBadge status={r.status} />
                        </div>
                        <div className="flex items-center gap-2 text-[12px] pg-mono text-[var(--pg-text-muted)]">
                          <span className="truncate">{pipeName}</span>
                          <span>·</span>
                          <span>{r.branch || "main"}</span>
                        </div>
                      </div>
                    </div>

                    <div className="text-right shrink-0 space-y-0.5">
                      <div className="pg-data-md text-[var(--pg-text)] pg-tnum">
                        {formatDuration(r.started_at, r.completed_at)}
                      </div>
                      <div title={formatIsoDateTime(ts)} className="text-[12px] text-[var(--pg-text-muted)] pg-tnum">
                        {formatRelativeTimeAgo(ts)}
                      </div>
                    </div>
                  </li>
                );
              })
            )}
          </ul>

          {/* Desktop sticky table (>= 768px) */}
          <div className="hidden md:block overflow-x-auto max-h-[600px]">
            <table className="w-full border-collapse text-left">
              <thead className="sticky top-0 z-10 bg-[var(--pg-panel)] border-b border-[var(--pg-line)]">
                {table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id}>
                    {hg.headers.map((header) => {
                      const sorted = header.column.getIsSorted();
                      const ariaSort =
                        sorted === "asc"
                          ? "ascending"
                          : sorted === "desc"
                          ? "descending"
                          : "none";
                      const alignRight = header.id === "duration" || header.id === "started_at";
                      return (
                        <th
                          key={header.id}
                          aria-sort={header.column.getCanSort() ? ariaSort : undefined}
                          className={`py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)] whitespace-nowrap ${
                            alignRight ? "text-right" : ""
                          }`}
                        >
                          <button
                            type="button"
                            onClick={header.column.getToggleSortingHandler()}
                            className="inline-flex items-center gap-1.5 text-inherit hover:text-[var(--pg-text)] bg-transparent cursor-pointer"
                          >
                            {flexRender(header.column.columnDef.header, header.getContext())}
                            {sorted === "asc" ? (
                              <ArrowUp size={13} strokeWidth={1.5} />
                            ) : sorted === "desc" ? (
                              <ArrowDown size={13} strokeWidth={1.5} />
                            ) : (
                              <ArrowUpDown size={13} strokeWidth={1.5} className="opacity-50" />
                            )}
                          </button>
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>
              <tbody className="divide-y divide-[var(--pg-line)]">
                {runsQuery.isLoading
                  ? [1, 2, 3].map((idx) => (
                      <tr key={idx} className="h-12">
                        <td className="px-4 py-2"><Skeleton width="100px" height="16px" /></td>
                        <td className="px-4 py-2"><Skeleton width="130px" height="22px" /></td>
                        <td className="px-4 py-2"><Skeleton width="76px" height="22px" /></td>
                        <td className="px-4 py-2"><Skeleton width="52px" height="16px" /></td>
                        <td className="px-4 py-2"><Skeleton width="76px" height="16px" /></td>
                      </tr>
                    ))
                  : rows.map((row) => (
                      <tr key={row.id} className="hover:bg-[var(--pg-raised)]/50 transition-colors">
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id} className="py-2.5 px-4 align-middle">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                    ))}
              </tbody>
            </table>
          </div>
          {!runsQuery.isLoading && <TablePager {...pager} />}
        </Panel>
      )}
    </div>
  );
}
