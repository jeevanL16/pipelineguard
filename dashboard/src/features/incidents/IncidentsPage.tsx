import React, { useMemo, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { ErrorPanel, useToast } from "../../ui";
import { ApiError, type ApiSecurityEvent } from "../../services/api";
import type { FindingStatus } from "../../rules/schemas";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import {
  rankNeedsAttention,
  useAuditLogsQuery,
  useFindingsQuery,
  useUpdateFindingStatusMutation,
} from "../findings/queries";
import { FeaturedFindingCard } from "../findings/components/FeaturedFindingCard";
import { FindingsTable } from "../findings/components/FindingsTable";
import { FindingDrawer } from "../findings/components/FindingDrawer";

export function IncidentsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { selectedPipelineId } = useOutletContext<DashboardOutletContext>();
  const { pushToast } = useToast();
  const eventsQuery = useFindingsQuery(selectedPipelineId);
  const auditQuery = useAuditLogsQuery(selectedPipelineId);
  const statusMutation = useUpdateFindingStatusMutation();
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  const drawerId = searchParams.get("finding");
  const events = eventsQuery.data ?? [];

  const activeIncidents = useMemo(() => {
    const ranked = rankNeedsAttention(events);
    return ranked.filter((e) => {
      const sev = (e.severity || "").toUpperCase();
      return sev === "CRITICAL" || sev === "HIGH";
    });
  }, [events]);

  const criticalCount = activeIncidents.filter(
    (e) => e.severity?.toUpperCase() === "CRITICAL"
  ).length;
  const highCount = activeIncidents.filter(
    (e) => e.severity?.toUpperCase() === "HIGH"
  ).length;

  const topIncident = activeIncidents[0] ?? null;

  const activeFinding = drawerId
    ? events.find((e) => e.event_id === drawerId) ?? null
    : null;

  const openDrawer = (eventId: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("finding", eventId);
    setSearchParams(next, { replace: false });
  };

  const closeDrawer = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("finding");
    setSearchParams(next, { replace: true });
  };

  const handleResolve = async (evt: ApiSecurityEvent) => {
    const prev = (evt.status || "OPEN") as FindingStatus;
    setResolvingId(evt.event_id);
    try {
      await statusMutation.mutateAsync({
        eventId: evt.event_id,
        status: "RESOLVED",
        previousStatus: prev,
      });
      pushToast({
        message: `${evt.event_id} resolved.`,
        tone: "pass",
        durationMs: 6000,
        actionLabel: "Undo",
        onAction: async () => {
          await statusMutation.mutateAsync({
            eventId: evt.event_id,
            status: prev,
            previousStatus: "RESOLVED",
          });
        },
      });
    } finally {
      setResolvingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="space-y-1">
          <h2 className="text-[22px] sm:text-[24px] leading-[1.2] font-semibold text-[var(--pg-text)] m-0">
            {activeIncidents.length > 0
              ? `${activeIncidents.length} high-severity incident${
                  activeIncidents.length === 1 ? "" : "s"
                } requiring action.`
              : "No active critical or high incidents."}
          </h2>
          <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
            Open or investigating critical and high findings awaiting containment or sign-off.
          </p>
        </div>

        <dl className="flex items-start gap-7 shrink-0 m-0">
          <div>
            <dd
              className="text-[24px] leading-none font-semibold pg-tnum m-0"
              style={{ color: criticalCount > 0 ? "var(--pg-critical)" : "var(--pg-pass)" }}
            >
              {criticalCount}
            </dd>
            <dt className="text-[12px] font-medium text-[var(--pg-text-muted)] mt-1">
              Critical
            </dt>
          </div>
          <div>
            <dd
              className="text-[24px] leading-none font-semibold pg-tnum m-0"
              style={{ color: highCount > 0 ? "var(--pg-high)" : "var(--pg-text)" }}
            >
              {highCount}
            </dd>
            <dt className="text-[12px] font-medium text-[var(--pg-text-muted)] mt-1">
              High
            </dt>
          </div>
        </dl>
      </div>

      {eventsQuery.isError && (
        <ErrorPanel
          message={
            eventsQuery.error instanceof Error
              ? eventsQuery.error.message
              : "Unable to load incidents."
          }
          requestId={eventsQuery.error instanceof ApiError ? eventsQuery.error.requestId : null}
          onRetry={() => eventsQuery.refetch()}
        />
      )}

      {!eventsQuery.isLoading && topIncident && (
        <FeaturedFindingCard
          finding={topIncident}
          resolving={resolvingId === topIncident.event_id}
          onOpenEvidence={openDrawer}
          onMarkResolved={handleResolve}
          hintText="Top active incident"
        />
      )}

      <FindingsTable
        events={activeIncidents}
        loading={eventsQuery.isLoading}
        selectedFindingId={drawerId}
        onSelectFinding={openDrawer}
        onStatusChange={async (eventId, nextStatus, previousStatus) => {
          await statusMutation.mutateAsync({
            eventId,
            status: nextStatus,
            previousStatus,
          });
        }}
      />

      <FindingDrawer
        finding={activeFinding}
        auditLogs={auditQuery.data ?? []}
        onClose={closeDrawer}
        pending={statusMutation.isPending}
        onStatusChange={async (eventId, nextStatus, previousStatus) => {
          await statusMutation.mutateAsync({
            eventId,
            status: nextStatus,
            previousStatus,
          });
        }}
      />
    </div>
  );
}
