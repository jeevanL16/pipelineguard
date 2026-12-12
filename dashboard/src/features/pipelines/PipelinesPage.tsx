import React, { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, useOutletContext } from "react-router-dom";
import { AlertTriangle, Check, GitBranch, GitFork, Globe, Loader2, RefreshCw, Trash2 } from "lucide-react";
import { Badge, Button, Dialog, EmptyState, ErrorPanel, LocalTime, MonoChip, Panel, Skeleton, useToast } from "../../ui";
import { SeverityShapeIcon } from "../../ui/Badge";
import { CI_GATE_THRESHOLD } from "../../rules/analyzer";
import { getSeverityMeta } from "../../rules/severity";
import { ApiError, type ApiPipeline } from "../../services/api";
import { useFindingsQuery } from "../findings/queries";
import {
  groupPipelineRiskSummaries,
  normalizeRepoKey,
} from "../findings/utils";
import {
  useDeletePipelineMutation,
  usePipelinesQuery,
  useScanAllPipelinesMutation,
  useScanConfigQuery,
  useScanPipelineMutation,
} from "./queries";
import type { DashboardOutletContext } from "../shell/DashboardShell";

function ScanStatusBadge({ pipeline }: { pipeline?: ApiPipeline }) {
  const previous = useRef<string | undefined>(undefined);
  const [completed, setCompleted] = useState(false);
  const status = (pipeline?.last_scan_status || "never").toLowerCase();
  useEffect(() => {
    const wasRunning = previous.current === "running" || previous.current === "queued";
    previous.current = status;
    setCompleted(status === "done" && wasRunning);
  }, [status]);
  if (status === "queued" || status === "running") {
    return (
      <span data-motion-scope className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-[4px] border border-[var(--pg-line)] bg-[var(--pg-raised)] text-[12px] font-medium text-[var(--pg-primary)]">
        <Loader2 aria-hidden="true" size={12} strokeWidth={1.5} className="motion-safe:animate-spin" />
        {status === "queued" ? "Queued" : "Scanning"}
      </span>
    );
  }
  if (status === "failed") {
    return <Badge severity="CRITICAL" label="Scan failed" />;
  }
  if (status === "done") {
    const files = pipeline?.last_scan_files ?? 0;
    return (
      <span data-motion-scope className={`inline-flex items-center gap-1 ${completed ? "pg-crossfade" : ""}`}>
      {completed && <Check size={13} aria-hidden="true" className="text-[var(--pg-pass)]" />}
      <Badge
        severity={files === 0 ? "MEDIUM" : "PASS"}
        label={files === 0 ? "No CI files" : `${files} file${files === 1 ? "" : "s"} scanned`}
      /></span>
    );
  }
  return (
    <span className="px-2 py-0.5 rounded-[4px] border border-[var(--pg-line)] bg-[var(--pg-raised)] text-[12px] text-[var(--pg-text-muted)]">
      Not scanned
    </span>
  );
}

export function PipelinesPage() {
  const { openConnectDialog } = useOutletContext<DashboardOutletContext>();
  const { pushToast } = useToast();
  const pipelinesQuery = usePipelinesQuery();
  const scanConfigQuery = useScanConfigQuery();
  const eventsQuery = useFindingsQuery();
  const scanMutation = useScanPipelineMutation();
  const scanAllMutation = useScanAllPipelinesMutation();
  const deleteMutation = useDeletePipelineMutation();
  const [confirmDelete, setConfirmDelete] = useState<ApiPipeline | null>(null);
  const [batch, setBatch] = useState<{ ids: string[]; originalScan: Map<string, string | null | undefined> } | null>(null);
  const [scanningId, setScanningId] = useState<string | null>(null);

  const pipelines = pipelinesQuery.data ?? [];
  const events = eventsQuery.data ?? [];
  const batchResults = batch ? pipelines.filter((pipeline) =>
    batch.ids.includes(pipeline.pipeline_id) && pipeline.last_scan_at !== batch.originalScan.get(pipeline.pipeline_id) &&
    (pipeline.last_scan_status === "done" || pipeline.last_scan_status === "failed")) : [];
  const batchStopped = batchResults.some((pipeline) => /rate limit|429/i.test(pipeline.last_scan_error ?? ""));
  const processed = batchResults.filter((pipeline) => !/^Stopped Scan All/i.test(pipeline.last_scan_error ?? "")).length;
  const hasTokenConfigured =
    scanConfigQuery.data && typeof scanConfigQuery.data.github_token_configured === "boolean"
      ? scanConfigQuery.data.github_token_configured
      : null;
  const anyBatchActive = pipelines.some(
    (p) => p.last_scan_status === "queued" || p.last_scan_status === "running"
  );
  const scannableCount = pipelines.filter((p) => Boolean(p.repository)).length;
  const unscannedCount = pipelines.filter(
    (p) => Boolean(p.repository) && (!p.last_scan_status || p.last_scan_status === "never")
  ).length;
  const rateLimitedPipeline = pipelines.find(
    (p) =>
      p.last_scan_status === "failed" &&
      Boolean(p.last_scan_error) &&
      (p.last_scan_error!.toLowerCase().includes("429") ||
        p.last_scan_error!.toLowerCase().includes("rate limit"))
  );

  const pipelineById = useMemo(
    () => new Map(pipelines.map((p) => [p.pipeline_id, p])),
    [pipelines]
  );

  // Detect duplicate (repository + branch) connections among active pipelines (R7)
  const duplicateMap = useMemo(() => {
    const byRepoKey = new Map<string, string[]>();
    for (const p of pipelines) {
      if (p.is_demo) continue;
      const key = normalizeRepoKey(p.repository, p.branch);
      if (!key) continue;
      const group = byRepoKey.get(key) ?? [];
      group.push(p.pipeline_id);
      byRepoKey.set(key, group);
    }
    const result = new Map<string, string[]>();
    for (const ids of byRepoKey.values()) {
      if (ids.length > 1) {
        for (const id of ids) {
          result.set(id, ids.filter((other) => other !== id));
        }
      }
    }
    return result;
  }, [pipelines]);

  const riskRows = useMemo(
    () => groupPipelineRiskSummaries(pipelines, events),
    [events, pipelines]
  );

  const handleRescan = async (pipelineId: string) => {
    setScanningId(pipelineId);
    try {
      await scanMutation.mutateAsync(pipelineId);
      pushToast({ message: `Scan queued for ${pipelineId}.`, tone: "pass" });
    } catch (err) {
      pushToast({
        message: err instanceof Error ? err.message : `Failed to trigger scan for ${pipelineId}.`,
        tone: "critical",
      });
    } finally {
      setScanningId(null);
    }
  };

  const handleScanAll = async () => {
    try {
      const originalScan = new Map(pipelines.map((pipeline) => [pipeline.pipeline_id, pipeline.last_scan_at]));
      const res = await scanAllMutation.mutateAsync();
      setBatch(res.queued_pipeline_ids.length ? { ids: res.queued_pipeline_ids, originalScan } : null);
      pushToast({
        message: res.message || `Queued scan for ${res.queued_count} pipeline(s).`,
        tone: res.queued_count > 0 ? "pass" : "neutral",
      });
    } catch (err) {
      pushToast({
        message: err instanceof Error ? err.message : "Failed to start Scan All.",
        tone: "critical",
      });
    }
  };

  const handleConfirmDelete = async () => {
    if (!confirmDelete) return;
    const targetId = confirmDelete.pipeline_id;
    try {
      await deleteMutation.mutateAsync(targetId);
      pushToast({ message: `Removed pipeline ${targetId}.`, tone: "neutral" });
      setConfirmDelete(null);
    } catch (err) {
      pushToast({
        message: err instanceof Error ? err.message : `Failed to remove ${targetId}.`,
        tone: "critical",
      });
    }
  };

  return (
    <div className="space-y-6">
      {(pipelinesQuery.isError || eventsQuery.isError) && (
        <ErrorPanel
          message={
            pipelinesQuery.error instanceof Error
              ? pipelinesQuery.error.message
              : eventsQuery.error instanceof Error
              ? eventsQuery.error.message
              : "Failed to load pipelines."
          }
          requestId={
            pipelinesQuery.error instanceof ApiError
              ? pipelinesQuery.error.requestId
              : eventsQuery.error instanceof ApiError
              ? eventsQuery.error.requestId
              : null
          }
          onRetry={() => {
            pipelinesQuery.refetch();
            eventsQuery.refetch();
          }}
        />
      )}

      {hasTokenConfigured === false && pipelines.length > 0 && (
        <div
          role="status"
          className="rounded-[8px] border border-[var(--pg-high)] bg-[var(--pg-high-tint)] px-4 py-3 text-[13px] text-[var(--pg-text)] flex flex-wrap items-start gap-2.5"
        >
          <AlertTriangle size={16} strokeWidth={1.6} className="shrink-0 mt-0.5 text-[var(--pg-high)]" />
          <div className="space-y-0.5">
            <div className="font-semibold">
              Server {scanConfigQuery.data?.token_env_var || "GITHUB_TOKEN"} is not configured (60 req/hr GitHub limit)
            </div>
            <div className="text-[var(--pg-text-muted)]">
              Unauthenticated GitHub requests are capped at 60/hour and batch scans may hit HTTP 429 limits. Set a fine-grained read-only token (Metadata + Contents read-only) in <span className="pg-mono text-[var(--pg-text)]">{scanConfigQuery.data?.token_env_var || "GITHUB_TOKEN"}</span>.
            </div>
          </div>
        </div>
      )}

      {rateLimitedPipeline && (
        <div
          role="alert"
          className="rounded-[8px] border border-[var(--pg-critical)] bg-[var(--pg-critical-tint)] px-4 py-3 text-[13px] text-[var(--pg-text)]"
        >
          <div className="font-semibold">GitHub API rate limit (HTTP 429) reached</div>
          <div className="text-[var(--pg-text-muted)] mt-0.5">
            {rateLimitedPipeline.last_scan_error}
          </div>
        </div>
      )}

      {pipelines.length > 0 && scannableCount > 0 && (
        <Panel padding="none" className="px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="text-[13px] text-[var(--pg-text-muted)]">
            <span className="font-medium text-[var(--pg-text)] pg-tnum">{scannableCount}</span>{" "}
            connected GitHub {scannableCount === 1 ? "repository" : "repositories"}
            {unscannedCount > 0 ? ` · ${unscannedCount} never scanned` : ""}
          </div>
          {batch && <span role="status" className="pg-body-sm pg-muted">{processed} of {batch.ids.length} processed{batchStopped ? " · Stopped at GitHub rate limit" : ""}</span>}
          <Button
            variant="secondary"
            size="compact"
            pending={scanAllMutation.isPending}
            pendingText="Queueing…"
            disabled={anyBatchActive || scanAllMutation.isPending}
            onClick={handleScanAll}
          >
            <RefreshCw size={13} strokeWidth={1.5} className={anyBatchActive ? "motion-safe:animate-spin" : ""} />
            Scan all pipelines
          </Button>
        </Panel>
      )}

      {pipelinesQuery.isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
          {[1, 2, 3].map((idx) => (
            <Panel key={idx} className="space-y-3">
              <Skeleton width="60%" height="20px" />
              <Skeleton width="85%" height="16px" />
              <Skeleton width="40%" height="16px" />
            </Panel>
          ))}
        </div>
      ) : pipelines.length === 0 ? (
        <EmptyState
          title="No pipelines connected"
          description="Connect a GitHub repository to scan workflow files, secrets, and CI configuration."
          actionLabel="Connect repository"
          onAction={() => openConnectDialog(document.activeElement instanceof HTMLElement ? document.activeElement : null)}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
          {riskRows.map((summary) => {
            const pipe = pipelineById.get(summary.pipelineId);
            const isClean = summary.openCount === 0;
            const meta = isClean
              ? getSeverityMeta("PASS")
              : getSeverityMeta(summary.worstSeverity);
            const barPct = isClean ? 0 : Math.min(100, Math.max(2, summary.maxScore));
            const repoText = pipe?.repository || "Local / manually registered";
            const scanStatus = (pipe?.last_scan_status || "never").toLowerCase();
            const isBusy = scanStatus === "queued" || scanStatus === "running" || scanningId === summary.pipelineId;
            const duplicates = duplicateMap.get(summary.pipelineId);

            return (
              <div key={summary.pipelineId}>
                <Panel padding="none" className="h-full overflow-hidden flex">
                  <div
                    aria-hidden="true"
                    className="w-[3px] shrink-0"
                    style={{ backgroundColor: meta.fgVar }}
                  />

                  <div className="flex-1 min-w-0 p-3 sm:p-4 flex flex-col justify-between gap-3">
                    <div className="space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 flex flex-wrap items-center gap-1.5">
                          <GitBranch
                            size={15}
                            strokeWidth={1.5}
                            className="text-[var(--pg-text-muted)] shrink-0"
                          />
                          <MonoChip title={summary.pipelineId}>{summary.pipelineId}</MonoChip>
                          {pipe?.is_demo && (
                            <span className="px-1.5 py-0.5 rounded-[4px] border border-[var(--pg-line-strong)] bg-[var(--pg-raised)] text-[12px] font-medium text-[var(--pg-text-muted)]">
                              Demo
                            </span>
                          )}
                          {duplicates && (
                            <span
                              title={`Duplicate repo + branch with: ${duplicates.join(", ")}`}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[4px] border border-[var(--pg-high)] bg-[var(--pg-high-tint)] text-[12px] font-medium text-[var(--pg-high)]"
                            >
                              <AlertTriangle size={11} strokeWidth={1.5} />
                              Duplicate
                            </span>
                          )}
                        </div>

                        {isClean ? (
                          <Badge severity="PASS" label="None open" />
                        ) : (
                          <Badge
                            severity={summary.worstSeverity}
                            label={`${summary.openCount} open`}
                          />
                        )}
                      </div>

                      <div
                        title={repoText}
                        className="flex items-center gap-2 text-[12px] pg-mono text-[var(--pg-text-muted)] min-w-0"
                      >
                        <Globe size={14} strokeWidth={1.5} className="shrink-0" />
                        <span className="truncate">{repoText}</span>
                      </div>

                      {/* Pipeline risk bullet bar vs Gate threshold */}
                      <div className="space-y-1.5 pt-1">
                        <div className="flex items-center justify-between text-[12px]">
                          <span className="text-[var(--pg-text-muted)]">
                            {isClean ? "Open findings" : "Max open score"}
                          </span>
                          <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--pg-text)] pg-tnum">
                            <span style={{ color: meta.fgVar }}>
                              <SeverityShapeIcon shape={meta.shape} />
                            </span>
                            {isClean ? "None recorded" : `${summary.maxScore} / 100`}
                          </span>
                        </div>
                        <div className="pg-scale-track relative h-2 w-full rounded-[4px] bg-[var(--pg-raised)] overflow-hidden" data-motion-scope>
                          <span
                            aria-hidden="true"
                            className="absolute top-0 bottom-0 w-px border-l border-dashed border-[var(--pg-line-strong)] z-10"
                            style={{ left: `${CI_GATE_THRESHOLD}%` }}
                          />
                          {barPct > 0 && (
                            <span
                              className="h-full rounded-[4px]"
                              style={{
                                width: `${barPct}%`,
                                backgroundColor: meta.fgVar,
                              }}
                            />
                          )}
                        </div>
                      </div>

                      {/* Real Scan Telemetry Status */}
                      <div className="pt-2.5 border-t border-[var(--pg-line)] space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <ScanStatusBadge pipeline={pipe} />
                          <span className="text-[12px] pg-mono text-[var(--pg-text-muted)] pg-tnum">
                            {pipe?.last_scan_ref ? pipe.last_scan_ref.slice(0, 7) : "—"}
                            {pipe?.last_scan_at && (
                              <>
                                {" · "}
                                <LocalTime iso={pipe.last_scan_at} mode="relative" />
                              </>
                            )}
                          </span>
                        </div>

                        {scanStatus === "failed" && pipe?.last_scan_error && (
                          <div
                            role="status"
                            className="rounded-[6px] border border-[var(--pg-critical)] bg-[var(--pg-critical-tint)] px-2.5 py-1.5 text-[12px] text-[var(--pg-text)] break-words"
                          >
                            {pipe.last_scan_error}
                          </div>
                        )}
                        {scanStatus === "done" && (pipe?.last_scan_files ?? 0) === 0 && (
                          <div className="text-[12px] text-[var(--pg-text-muted)]">
                            {pipe?.last_scan_error || "No CI files found"}
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="pt-3 border-t border-[var(--pg-line)] flex flex-wrap items-center justify-between gap-2 text-[12px] text-[var(--pg-text-muted)]">
                      <span className="inline-flex items-center gap-1.5 pg-mono">
                        <GitFork size={14} strokeWidth={1.5} />
                        {pipe?.branch || "main"}
                      </span>
                      <div className="flex flex-wrap items-center gap-2">
                        {pipe?.repository && (
                          <Button
                            variant="secondary"
                            size="compact"
                            disabled={isBusy}
                            onClick={() => handleRescan(summary.pipelineId)}
                          >
                            <RefreshCw size={12} strokeWidth={1.5} className={isBusy ? "motion-safe:animate-spin" : ""} />
                            {scanStatus === "never" ? "Scan" : "Rescan"}
                          </Button>
                        )}
                        <NavLink
                          to={`/app/findings?pipeline=${encodeURIComponent(summary.pipelineId)}`}
                          className="font-medium text-[var(--pg-primary)] hover:underline no-underline px-1"
                        >
                          View findings
                        </NavLink>
                        {pipe && (
                          <button
                            type="button"
                            aria-label={`Delete pipeline ${summary.pipelineId}`}
                            onClick={() => setConfirmDelete(pipe)}
                            className="p-1 rounded-[4px] text-[var(--pg-text-muted)] hover:text-[var(--pg-critical)] hover:bg-[var(--pg-critical-tint)] cursor-pointer bg-transparent"
                          >
                            <Trash2 size={14} strokeWidth={1.5} />
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                </Panel>
              </div>
            );
          })}
        </div>
      )}

      <Dialog
        open={Boolean(confirmDelete)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) setConfirmDelete(null);
        }}
        title="Delete pipeline connection"
        description={`Remove ${confirmDelete?.pipeline_id ?? ""} and all scan findings and run history stored for it?`}
      >
        <div className="space-y-4">
          {confirmDelete?.repository && (
            <div className="rounded-[6px] border border-[var(--pg-line)] bg-[var(--pg-raised)] px-3 py-2 text-[13px] pg-mono text-[var(--pg-text)] break-all">
              {confirmDelete.repository} ({confirmDelete.branch || "main"})
            </div>
          )}
          <div className="flex items-center justify-end gap-3">
            <Button
              variant="secondary"
              disabled={deleteMutation.isPending}
              onClick={() => setConfirmDelete(null)}
            >
              Cancel
            </Button>
            <Button
              variant="danger"
              pending={deleteMutation.isPending}
              pendingText="Deleting…"
              onClick={handleConfirmDelete}
            >
              Delete pipeline
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
