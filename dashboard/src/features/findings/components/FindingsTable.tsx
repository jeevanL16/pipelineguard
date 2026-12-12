import React, { startTransition, useEffect, useMemo, useOptimistic, useState } from "react";
import { flexRender, type SortingState } from "@tanstack/react-table";
import {
  getCoreRowModel,
  getSortedRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { TablePager, useTablePage } from "../../../ui/TablePager";
import {
  AgeBar,
  Badge,
  EmptyState,
  LocalTime,
  MonoChip,
  Select,
  Skeleton,
  useToast,
} from "../../../ui";
import { getSeverityMeta, SEVERITY_META, STATUS_LABELS, STATUS_VERBS } from "../../../rules/severity";
import type { FindingStatus } from "../../../rules/schemas";
import type { ApiSecurityEvent } from "../../../services/api";
import {
  extractOffendingEvidence,
  formatShortAge,
  formatUtcIso,
  inferRuleForEvent,
  splitFindingDescription,
} from "../utils";

export type TableDensity = "compact" | "default" | "comfortable";

const DENSITY_KEY = "pg-table-density";

const DENSITY_ROW_HEIGHT: Record<TableDensity, string> = {
  compact: "h-10",
  default: "min-h-[60px]",
  comfortable: "min-h-[70px]",
};

const DENSITY_PAD: Record<TableDensity, string> = {
  compact: "py-1.5 px-3",
  default: "py-2 px-3",
  comfortable: "py-3.5 px-4",
};

const STATUS_SELECT_OPTIONS: readonly { value: FindingStatus; label: string }[] = [
  { value: "OPEN", label: STATUS_LABELS.OPEN },
  { value: "INVESTIGATING", label: STATUS_LABELS.INVESTIGATING },
  { value: "RESOLVED", label: STATUS_LABELS.RESOLVED },
  { value: "FALSE_POSITIVE", label: STATUS_LABELS.FALSE_POSITIVE },
];

export interface FindingsTableProps {
  events: readonly ApiSecurityEvent[];
  loading: boolean;
  onSelectFinding: (eventId: string) => void;
  selectedFindingId?: string | null;
  onStatusChange: (eventId: string, nextStatus: FindingStatus, prevStatus: string) => Promise<void>;
  hasActiveFilters?: boolean;
  onClearFilters?: () => void;
}

export function FindingsTable({
  events,
  loading,
  onSelectFinding,
  selectedFindingId,
  onStatusChange,
  hasActiveFilters = false,
  onClearFilters,
}: FindingsTableProps) {
  const { pushToast } = useToast();
  const [sorting, setSorting] = useState<SortingState>([{ id: "severity", desc: false }]);
  const [density, setDensity] = useState<TableDensity>(() => {
    try {
      const saved = localStorage.getItem(DENSITY_KEY);
      if (saved === "compact" || saved === "default" || saved === "comfortable") {
        return saved;
      }
    } catch {
      // ignore
    }
    return "default";
  });
  const [focusedIndex, setFocusedIndex] = useState<number>(-1);
  const [flashingId, setFlashingId] = useState<string | null>(null);

  const [optimisticEvents, applyOptimistic] = useOptimistic(
    events as ApiSecurityEvent[],
    (state, update: { eventId: string; status: FindingStatus }) =>
      state.map((e) =>
        e.event_id === update.eventId ? { ...e, status: update.status } : e
      )
  );

  const changeDensity = (next: TableDensity) => {
    setDensity(next);
    try {
      localStorage.setItem(DENSITY_KEY, next);
    } catch {
      // ignore
    }
  };

  const triggerStatusChange = (
    eventId: string,
    nextStatus: FindingStatus,
    previousStatus: string
  ) => {
    if (nextStatus === previousStatus) return;

    setFlashingId(eventId);
    setTimeout(() => setFlashingId((cur) => (cur === eventId ? null : cur)), 620);

    startTransition(async () => {
      applyOptimistic({ eventId, status: nextStatus });
      try {
        await onStatusChange(eventId, nextStatus, previousStatus);
        const verb = STATUS_VERBS[nextStatus];
        pushToast({
          message: `${eventId} ${verb}.`,
          tone: nextStatus === "RESOLVED" ? "pass" : "neutral",
          durationMs: 6000,
          actionLabel: "Undo",
          onAction: async () => {
            startTransition(async () => {
              applyOptimistic({
                eventId,
                status: (previousStatus as FindingStatus) || "OPEN",
              });
              await onStatusChange(
                eventId,
                (previousStatus as FindingStatus) || "OPEN",
                nextStatus
              );
              setFlashingId(eventId);
              setTimeout(() => setFlashingId((cur) => (cur === eventId ? null : cur)), 620);
            });
          },
        });
      } catch (err) {
        pushToast({
          message:
            err instanceof Error
              ? `Unable to update status: ${err.message}`
              : "Unable to update status.",
          tone: "critical",
        });
      }
    });
  };

  const columns = useMemo<LegacyColumnDef<ApiSecurityEvent>[]>(
    () => [
      {
        id: "rule",
        header: "Finding",
        accessorFn: (row) => `${row.event_id} ${row.description}`,
        cell: ({ row }) => {
          const evt = row.original;
          const rule = inferRuleForEvent(evt);
          const meta = getSeverityMeta(evt.severity);
          const split = splitFindingDescription(evt);
          const displayId = rule?.id ?? (/^PG-/.test(evt.event_type) ? evt.event_type : evt.event_id);
          const evidence = extractOffendingEvidence(evt);
          const path = evt.file_path ?? evidence?.filePath;
          const line = evt.line_number ?? evidence?.lineNumber;
          const location = path && `${path}${line != null ? `:${line}` : ""}`;

          return (
            <div className="flex items-center gap-3 min-w-[168px] max-w-[400px]">
              <span
                aria-hidden="true"
                className="w-[3px] h-10 rounded-[1.5px] shrink-0"
                style={{ backgroundColor: meta.fgVar }}
              />
              <div className="min-w-0 space-y-0.5">
                <div
                  title={evt.description}
                  className="text-[13px] leading-[1.35] font-semibold text-[var(--pg-text)] break-words lg:truncate"
                >
                  {split.headline}
                </div>
                <div className="flex flex-wrap items-center gap-x-2 text-[12px] pg-muted">
                  <code>{displayId}</code>
                  {evt.is_demo && <span className="font-medium">Demo</span>}
                </div>
                {location && <code className="block break-all text-[12px] pg-muted">{location}</code>}
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 pt-0.5 lg:hidden pg-label-sm pg-muted">
                  <Badge severity={evt.severity} />
                  <span>{STATUS_LABELS[evt.status as FindingStatus] ?? evt.status}</span>
                  <LocalTime iso={evt.timestamp || evt.created_at} mode="short-age" />
                </div>
              </div>
            </div>
          );
        },
      },
      {
        id: "severity",
        header: "Severity",
        accessorFn: (row) => {
          const key = (row.severity || "INFO").toUpperCase() as keyof typeof SEVERITY_META;
          return SEVERITY_META[key]?.order ?? 99;
        },
        cell: ({ row }) => <Badge severity={row.original.severity} />,
      },
      {
        id: "risk_score",
        header: "Risk",
        accessorKey: "risk_score",
        cell: ({ row }) => (
          <div className="text-right pg-data-md text-[var(--pg-text)] pg-tnum">
            {row.original.risk_score}
          </div>
        ),
      },
      {
        id: "pipeline_id",
        header: "Pipeline",
        accessorFn: (row) => row.pipeline_id || "global",
        cell: ({ row }) => (
          <MonoChip title={row.original.pipeline_id || "global"}>
            {row.original.pipeline_id || "global"}
          </MonoChip>
        ),
      },
      {
        id: "timestamp",
        header: "Age",
        accessorFn: (row) => row.timestamp || row.created_at || "",
        cell: ({ row }) => {
          const ts = row.original.timestamp || row.original.created_at;
          return (
            <div title={formatUtcIso(ts)} className="flex justify-end">
              <AgeBar
                ageLabel={formatShortAge(ts)}
                timestamp={ts}
                severity={row.original.severity}
              />
            </div>
          );
        },
      },
      {
        id: "status",
        header: "Status",
        accessorKey: "status",
        enableSorting: true,
        cell: ({ row }) => {
          const evt = row.original;
          return (
            <div onClick={(e) => e.stopPropagation()}>
              <Select
                size="compact"
                ariaLabel={`Status for ${evt.event_id}`}
                value={evt.status || "OPEN"}
                options={STATUS_SELECT_OPTIONS}
                onValueChange={(next) =>
                  triggerStatusChange(evt.event_id, next as FindingStatus, evt.status || "OPEN")
                }
              />
            </div>
          );
        },
      },
    ],
    []
  );

  const table = useLegacyTable({
    data: optimisticEvents,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  const { rows, ...pager } = useTablePage(table.getRowModel().rows);

  // j / k row navigation and Enter to open evidence drawer
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.ctrlKey || e.metaKey || e.altKey) return;
      if (document.querySelector('[role="dialog"]')) return;
      if (rows.length === 0) return;

      if (e.key === "j") {
        e.preventDefault();
        setFocusedIndex((prev) => Math.min(rows.length - 1, prev + 1));
      } else if (e.key === "k") {
        e.preventDefault();
        setFocusedIndex((prev) => Math.max(0, prev <= 0 ? 0 : prev - 1));
      } else if (e.key === "Enter" && tag !== "BUTTON" && tag !== "A" && focusedIndex >= 0 && rows[focusedIndex]) {
        e.preventDefault();
        onSelectFinding(rows[focusedIndex].original.event_id);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [rows, focusedIndex, onSelectFinding]);

  if (!loading && rows.length === 0) {
    return (
      <EmptyState
        title={hasActiveFilters ? "No findings match these filters" : "No findings recorded"}
        description={
          hasActiveFilters
            ? "Reset severity or status filters to inspect all recorded pipeline findings."
            : "Connect a repository and trigger a pipeline run to collect findings."
        }
        actionLabel={hasActiveFilters && onClearFilters ? "Clear filters" : undefined}
        onAction={onClearFilters}
      />
    );
  }

  return (
    <div className="pg-panel overflow-hidden">
      {/* Toolbar: density switcher + keyboard hint */}
      <div className="px-4 py-2.5 border-b border-[var(--pg-line)] flex flex-wrap items-center justify-between gap-3">
        <div className="pg-body-sm text-[var(--pg-text-muted)] pg-tnum">
          {loading ? "Loading findings…" : `${pager.total} findings`}
        </div>

        <div className="flex items-center gap-3">
          <span className="hidden lg:inline text-[12px] text-[var(--pg-text-muted)]">
            Press j / k to move, Enter to inspect
          </span>
          <div
            role="group"
            aria-label="Row density"
            className="hidden md:inline-flex items-center rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-canvas)] p-0.5"
          >
            {(["compact", "default", "comfortable"] as const).map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={density === d}
                onClick={() => changeDensity(d)}
                className={`px-2 py-1 rounded-[4px] pg-label-sm capitalize cursor-pointer transition-colors ${
                  density === d
                    ? "bg-[var(--pg-raised)] text-[var(--pg-text)]"
                    : "text-[var(--pg-text-muted)] hover:text-[var(--pg-text)]"
                }`}
              >
                {d}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="pg-table-wrap" tabIndex={0} role="region" aria-label="Findings table">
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
                  const alignRight = header.id === "risk_score" || header.id === "timestamp";
                  return (
                    <th
                      key={header.id}
                      aria-sort={header.column.getCanSort() ? ariaSort : undefined}
                      className={`${header.id === "rule" ? "" : "hidden lg:table-cell"} py-2 px-2.5 pg-label-sm text-[var(--pg-text-muted)] whitespace-nowrap bg-[var(--pg-panel)] ${
                        alignRight ? "text-right" : ""
                      }`}
                    >
                      {header.column.getCanSort() ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="inline-flex items-center gap-1.5 text-inherit hover:text-[var(--pg-text)] cursor-pointer bg-transparent"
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
                      ) : (
                        flexRender(header.column.columnDef.header, header.getContext())
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>

          <tbody key={JSON.stringify(sorting)} data-motion-scope className="pg-crossfade divide-y divide-[var(--pg-line)]">
            {loading
              ? [1, 2, 3, 4].map((idx) => (
                  <tr key={`skel-${idx}`} className="h-14">
                    <td className="px-4 py-2"><Skeleton width="min(260px, 100%)" height="18px" /></td>
                    <td className="hidden px-4 py-2 lg:table-cell"><Skeleton width="72px" height="22px" /></td>
                    <td className="hidden px-4 py-2 lg:table-cell"><Skeleton width="32px" height="16px" /></td>
                    <td className="hidden px-4 py-2 lg:table-cell"><Skeleton width="130px" height="22px" /></td>
                    <td className="hidden px-4 py-2 lg:table-cell"><Skeleton width="60px" height="16px" /></td>
                    <td className="hidden px-4 py-2 lg:table-cell"><Skeleton width="110px" height="28px" /></td>
                  </tr>
                ))
              : rows.map((row, idx) => {
                  const evt = row.original;
                  const isFocused = focusedIndex === idx;
                  const isSelected = selectedFindingId === evt.event_id;
                  const isFlashing = flashingId === evt.event_id;

                  return (
                    <tr
                      key={row.id}
                      tabIndex={0}
                      onClick={() => {
                        setFocusedIndex(idx);
                        onSelectFinding(evt.event_id);
                      }}
                      onKeyDown={(e) => {
                        if (e.target !== e.currentTarget) return;
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setFocusedIndex(idx);
                          onSelectFinding(evt.event_id);
                        }
                      }}
                      className={`cursor-pointer transition-colors duration-120 hover:bg-[var(--pg-raised)]/60 focus-visible:outline-2 focus-visible:outline-[var(--pg-primary)] focus-visible:outline-offset-[-2px] ${
                        DENSITY_ROW_HEIGHT[density]
                      } ${isSelected || isFocused ? "bg-[var(--pg-raised)]/70" : ""} ${
                        isFlashing ? "pg-row-flash" : ""
                      }`}
                    >
                      {row.getVisibleCells().map((cell) => (
                        <td
                          key={cell.id}
                          className={`${cell.column.id === "rule" ? "" : "hidden lg:table-cell"} ${DENSITY_PAD[density]} align-middle rounded-none`}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  );
                })}
          </tbody>
        </table>
      </div>
      {!loading && <TablePager {...pager} setPage={(page) => {
        setFocusedIndex(-1);
        pager.setPage(page);
      }} />}
    </div>
  );
}
