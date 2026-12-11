import React, { useMemo, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { Chip, ErrorPanel, useToast } from "../../ui";
import { ApiError, type ApiSecurityEvent } from "../../services/api";
import type { FindingStatus, Severity } from "../../rules/schemas";
import { STATUS_LABELS } from "../../rules/severity";
import { usePipelinesQuery } from "../pipelines/queries";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import {
  rankNeedsAttention,
  useAuditLogsQuery,
  useFindingsQuery,
  useUpdateFindingStatusMutation,
} from "./queries";
import { FeaturedFindingCard } from "./components/FeaturedFindingCard";
import { FindingsTable } from "./components/FindingsTable";
import { FindingDrawer } from "./components/FindingDrawer";

const SEVERITY_FILTERS: readonly Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];
const STATUS_FILTERS: readonly FindingStatus[] = [
  "OPEN",
  "INVESTIGATING",
  "RESOLVED",
  "FALSE_POSITIVE",
];

export function FindingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { selectedPipelineId } = useOutletContext<DashboardOutletContext>();
  const { pushToast } = useToast();
  const pipelinesQuery = usePipelinesQuery();
  const eventsQuery = useFindingsQuery(selectedPipelineId);
  const auditQuery = useAuditLogsQuery(selectedPipelineId);
  const statusMutation = useUpdateFindingStatusMutation();
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const selectedPipelineMeta = useMemo(
    () => (pipelinesQuery.data ?? []).find((p) => p.pipeline_id === selectedPipelineId) ?? null,
    [pipelinesQuery.data, selectedPipelineId]
  );

  const selectedSevs = (searchParams.get("severity") || "")
    .split(",")
    .filter(Boolean);
  const selectedStatuses = (searchParams.get("status") || "")
    .split(",")
    .filter(Boolean);
  const drawerId = searchParams.get("finding");

  const toggleParamValue = (key: "severity" | "status", val: string) => {
    const next = new URLSearchParams(searchParams);
    const current = (next.get(key) || "").split(",").filter(Boolean);
    const updated = current.includes(val)
      ? current.filter((x) => x !== val)
      : [...current, val];
    if (updated.length > 0) {
      next.set(key, updated.join(","));
    } else {
      next.delete(key);
    }
    setSearchParams(next, { replace: true });
  };

  const clearFilters = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("severity");
    next.delete("status");
    setSearchParams(next, { replace: true });
  };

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

  const events = eventsQuery.data ?? [];
  const filtered = useMemo(
    () =>
      events.filter((evt) => {
        const sevOk =
          selectedSevs.length === 0 ||
          selectedSevs.includes((evt.severity || "").toUpperCase());
        const statusOk =
          selectedStatuses.length === 0 ||
          selectedStatuses.includes((evt.status || "OPEN").toUpperCase());
        return sevOk && statusOk;
      }),
    [events, selectedSevs, selectedStatuses]
  );

  const topOpenFinding = useMemo(
    () => rankNeedsAttention(filtered)[0] ?? null,
    [filtered]
  );

  const activeFinding = drawerId
    ? events.find((e) => e.event_id === drawerId) ?? null
    : null;

  const handleFeaturedResolve = async (evt: ApiSecurityEvent) => {
    const prev = (evt.status || "OPEN") as FindingStatus;
    setResolvingId(evt.event_id);
    try {
      await statusMutation.mutateAsync({
        eventId: evt.event_id,
        status: "RESOLVED",
        previousStatus: prev,
      });
      pushToast({
        message: `${evt.event_id} marked resolved.`,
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
    <div className="space-y-5">

      {/* URL-synced filter chips */}
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by severity">
          <span className="pg-label-sm text-[var(--pg-text-muted)] mr-1">Severity</span>
          {SEVERITY_FILTERS.map((sev) => (
            <Chip
              key={sev}
              selected={selectedSevs.includes(sev)}
              onClick={() => toggleParamValue("severity", sev)}
            >
              {sev.charAt(0) + sev.slice(1).toLowerCase()}
            </Chip>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by status">
          <span className="pg-label-sm text-[var(--pg-text-muted)] mr-1">Status</span>
          {STATUS_FILTERS.map((st) => (
            <Chip
              key={st}
              selected={selectedStatuses.includes(st)}
              onClick={() => toggleParamValue("status", st)}
            >
              {STATUS_LABELS[st]}
            </Chip>
          ))}
        </div>
      </div>

      {selectedPipelineMeta?.last_scan_status === "failed" && selectedPipelineMeta.last_scan_error && (
        <ErrorPanel
          message={`Latest scan for ${selectedPipelineMeta.pipeline_id} failed: ${selectedPipelineMeta.last_scan_error}`}
          onRetry={() => pipelinesQuery.refetch()}
        />
      )}

      {selectedPipelineMeta?.last_scan_status === "done" &&
        (selectedPipelineMeta.last_scan_files ?? 0) === 0 &&
        events.length === 0 &&
        !eventsQuery.isLoading && (
          <div className="rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-raised)] px-4 py-3 text-[13px] text-[var(--pg-text-muted)]">
            {selectedPipelineMeta.pipeline_id}: No CI files found during the latest scan.
          </div>
        )}

      {eventsQuery.isError && (
        <ErrorPanel
          message={
            eventsQuery.error instanceof Error
              ? eventsQuery.error.message
              : "Failed to load findings."
          }
          requestId={
            eventsQuery.error instanceof ApiError ? eventsQuery.error.requestId : null
          }
          onRetry={() => eventsQuery.refetch()}
        />
      )}

      {!eventsQuery.isLoading && topOpenFinding && (
        <FeaturedFindingCard
          heading="h2"
          finding={topOpenFinding}
          resolving={resolvingId === topOpenFinding.event_id}
          onOpenEvidence={openDrawer}
          onMarkResolved={handleFeaturedResolve}
          hintText="Priority open finding"
        />
      )}

      <FindingsTable
        events={filtered}
        loading={eventsQuery.isLoading}
        selectedFindingId={drawerId}
        onSelectFinding={openDrawer}
        hasActiveFilters={selectedSevs.length > 0 || selectedStatuses.length > 0}
        onClearFilters={clearFilters}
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
