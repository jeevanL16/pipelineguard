import React, { useMemo, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import { ArrowDownUp } from "lucide-react";
import { Button, EmptyState, ErrorPanel, MonoChip, Panel, Skeleton } from "../../ui";
import { SeverityShapeIcon } from "../../ui/Badge";
import { ApiError } from "../../services/api";
import { useAuditLogsQuery } from "../findings/queries";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import {
  formatAuditTransitionSummary,
  formatIsoDateTime,
  formatRelativeTimeAgo,
} from "../findings/utils";

export function AuditLogPage() {
  const navigate = useNavigate();
  const { selectedPipelineId } = useOutletContext<DashboardOutletContext>();
  const auditQuery = useAuditLogsQuery(selectedPipelineId);
  const [newestFirst, setNewestFirst] = useState(true);

  const records = useMemo(() => {
    const items = [...(auditQuery.data ?? [])];
    items.sort((a, b) => {
      const ta = Date.parse(a.changed_at || "") || a.id;
      const tb = Date.parse(b.changed_at || "") || b.id;
      return newestFirst ? tb - ta : ta - tb;
    });
    return items;
  }, [auditQuery.data, newestFirst]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">

        {records.length > 0 && (
          <Button
            variant="secondary"
            size="compact"
            onClick={() => setNewestFirst((p) => !p)}
          >
            <ArrowDownUp size={14} strokeWidth={1.5} />
            {newestFirst ? "Newest first" : "Oldest first"}
          </Button>
        )}
      </div>

      {auditQuery.isError && (
        <ErrorPanel
          message={
            auditQuery.error instanceof Error
              ? auditQuery.error.message
              : "Failed to load audit log."
          }
          requestId={auditQuery.error instanceof ApiError ? auditQuery.error.requestId : null}
          onRetry={() => auditQuery.refetch()}
        />
      )}

      {!auditQuery.isLoading && records.length === 0 ? (
        <EmptyState
          title="No audit entries yet"
          description="Changing a finding status records a permanent entry here."
        />
      ) : (
        <Panel padding="none" className="overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--pg-line)] flex items-baseline justify-between gap-4">
            <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
              Audit decisions
            </h2>
            <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum">
              {auditQuery.isLoading ? "Loading…" : `${records.length} recorded`}
            </span>
          </div>

          {auditQuery.isLoading ? (
            <div className="p-5 space-y-3">
              {[1, 2, 3].map((i) => (
                <Skeleton key={i} width="100%" height="44px" />
              ))}
            </div>
          ) : (
            <ul className="m-0 p-0 list-none divide-y divide-[var(--pg-line)]">
              {records.map((entry) => {
                const summary = formatAuditTransitionSummary(entry);
                const iso = formatIsoDateTime(entry.changed_at);
                const rel = formatRelativeTimeAgo(entry.changed_at);

                return (
                  <li key={entry.id}>
                    <button
                      type="button"
                      onClick={() =>
                        navigate(
                          `/app/findings?finding=${encodeURIComponent(entry.event_id)}${
                            selectedPipelineId ? `&pipeline=${encodeURIComponent(selectedPipelineId)}` : ""
                          }`
                        )
                      }
                      className="w-full px-5 py-3.5 text-left flex flex-wrap items-center justify-between gap-3 hover:bg-[var(--pg-raised)]/50 transition-colors cursor-pointer bg-transparent"
                    >
                      <div className="flex items-center gap-3 min-w-0 flex-1">
                        <span style={{ color: "var(--pg-pass)" }} className="shrink-0">
                          <SeverityShapeIcon shape="check" />
                        </span>
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              title={summary}
                              className="text-[15px] font-semibold text-[var(--pg-text)]"
                            >
                              {summary}
                            </span>
                            <MonoChip>{entry.actor}</MonoChip>
                            {entry.is_demo && (
                              <span className="px-1.5 py-0 rounded-[3px] border border-[var(--pg-line-strong)] bg-[var(--pg-raised)] text-[12px] font-medium text-[var(--pg-text-muted)]">
                                Demo
                              </span>
                            )}
                          </div>
                          <div className="text-[12px] pg-mono text-[var(--pg-text-muted)]">
                            Record #{entry.id} · {entry.previous_status || "NEW"} → {entry.new_status}
                          </div>
                        </div>
                      </div>

                      <div className="text-right shrink-0 space-y-0.5">
                        <div className="text-[13px] font-medium text-[var(--pg-text)] pg-tnum">
                          {rel}
                        </div>
                        <div className="text-[12px] text-[var(--pg-text-muted)] pg-tnum">
                          {iso}
                        </div>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      )}
    </div>
  );
}
