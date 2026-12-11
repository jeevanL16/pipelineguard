import React, { useCallback, useEffect, useMemo, useState } from "react";
import { DeferredRiskTrend } from "./DeferredRiskTrend";
import { OverviewMetric } from "./OverviewMetric";
import { NavLink, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import {
  DecisionList,
  ErrorPanel,
  Panel,
  PipelineRiskList,
  Skeleton,
  useToast,
} from "../../ui";
import { SeverityShapeIcon } from "../../ui/Badge";
import { CI_GATE_THRESHOLD } from "../../rules/analyzer";
import { ApiError, type ApiSecurityEvent } from "../../services/api";
import {
  rankNeedsAttention,
  useAuditLogsQuery,
  useFindingsQuery,
  useUpdateFindingStatusMutation,
} from "../findings/queries";
import { NeedsAttentionQueue } from "../findings/components/NeedsAttentionQueue";
import { FindingDrawer } from "../findings/components/FindingDrawer";
import { usePipelinesQuery, useRunsQuery } from "../pipelines/queries";
import { ConnectRepositoryForm } from "../pipelines/components/ConnectRepositoryForm";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import {
  formatOpenDurationPhrase,
  groupPipelineRiskSummaries,
} from "../findings/utils";

export function OverviewPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { openConnectDialog, selectedPipelineId } = useOutletContext<DashboardOutletContext>();
  const { pushToast } = useToast();

  const eventsQuery = useFindingsQuery(selectedPipelineId);
  const pipelinesQuery = usePipelinesQuery();
  const runsQuery = useRunsQuery(selectedPipelineId);
  const auditQuery = useAuditLogsQuery(selectedPipelineId);
  const statusMutation = useUpdateFindingStatusMutation();

  const [metricsDate] = useState(Date.now);
  const [focusedIndex, setFocusedIndex] = useState<number>(-1);
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  const selectedFindingId = searchParams.get("finding");
  const openDrawer = useCallback(
    (eventId: string) => {
      const next = new URLSearchParams(searchParams);
      next.set("finding", eventId);
      setSearchParams(next, { replace: false });
    },
    [searchParams, setSearchParams]
  );

  const closeDrawer = useCallback(() => {
    const next = new URLSearchParams(searchParams);
    next.delete("finding");
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams]);

  const events = eventsQuery.data ?? [];
  const pipelines = pipelinesQuery.data ?? [];
  const scopedPipelines = useMemo(
    () =>
      selectedPipelineId
        ? pipelines.filter((p) => p.pipeline_id === selectedPipelineId)
        : pipelines,
    [pipelines, selectedPipelineId]
  );
  const selectedPipelineMeta = useMemo(
    () => (selectedPipelineId ? scopedPipelines[0] ?? null : null),
    [scopedPipelines, selectedPipelineId]
  );
  const runs = runsQuery.data ?? [];
  const auditLogs = auditQuery.data ?? [];

  const ranked = useMemo(() => rankNeedsAttention(events), [events]);
  const visibleQueue = useMemo(() => ranked.slice(0, 5), [ranked]);

  // J / K / Enter / Esc keyboard navigation across Needs attention items
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }

      if (e.key === "Escape") {
        if (selectedFindingId) {
          closeDrawer();
        } else if (focusedIndex !== -1) {
          setFocusedIndex(-1);
        }
        return;
      }

      if (selectedFindingId || visibleQueue.length === 0) return;

      if (e.key === "j" || e.key === "J") {
        e.preventDefault();
        setFocusedIndex((prev) =>
          prev < 0 ? 0 : Math.min(visibleQueue.length - 1, prev + 1)
        );
      } else if (e.key === "k" || e.key === "K") {
        e.preventDefault();
        setFocusedIndex((prev) => (prev <= 0 ? 0 : prev - 1));
      } else if (e.key === "Enter" && focusedIndex >= 0) {
        if (target && (target.tagName === "BUTTON" || target.tagName === "A")) {
          return;
        }
        const chosen = visibleQueue[focusedIndex];
        if (chosen) {
          e.preventDefault();
          openDrawer(chosen.event_id);
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [closeDrawer, focusedIndex, openDrawer, selectedFindingId, visibleQueue]);

  const openEvents = ranked;
  const criticalCount = openEvents.filter(
    (e) => e.severity?.toUpperCase() === "CRITICAL"
  ).length;
  const highCount = openEvents.filter(
    (e) => e.severity?.toUpperCase() === "HIGH"
  ).length;
  const mediumCount = openEvents.filter(
    (e) => e.severity?.toUpperCase() === "MEDIUM"
  ).length;
  const lowCount = openEvents.filter(
    (e) => e.severity?.toUpperCase() === "LOW"
  ).length;

  const criticalPipelinesCount = new Set(
    openEvents
      .filter((e) => e.severity?.toUpperCase() === "CRITICAL")
      .map((e) => e.pipeline_id)
  ).size;
  const openPipelinesCount = new Set(openEvents.map((e) => e.pipeline_id)).size;

  const oldestTimestamp = useMemo(() => {
    if (openEvents.length === 0) return null;
    let minTs = Infinity;
    for (const evt of openEvents) {
      const ts = Date.parse(evt.timestamp || evt.created_at || "");
      if (!Number.isNaN(ts) && ts < minTs) {
        minTs = ts;
      }
    }
    return minTs === Infinity ? null : new Date(minTs).toISOString();
  }, [openEvents]);

  const oldestSentence = useMemo(() => {
    if (openEvents.length === 0 || !oldestTimestamp) {
      return "Connect another repository or inspect historical verification records below.";
    }
    const phrase = formatOpenDurationPhrase(oldestTimestamp);
    if (phrase.startsWith("Open for ")) {
      return `The oldest has been ${phrase.charAt(0).toLowerCase()}${phrase.slice(1)}. Start with the top item below.`;
    }
    return "Newest finding opened moments ago. Start with the top item below.";
  }, [oldestTimestamp, openEvents.length]);

  const totalOpenForBar = criticalCount + highCount + mediumCount + lowCount;
  const barSegments = useMemo(() => {
    if (totalOpenForBar === 0) return [];
    const defs = [
      { key: "critical", count: criticalCount, label: `${criticalCount} critical`, color: "var(--pg-critical)", shape: "diamond" as const },
      { key: "high", count: highCount, label: `${highCount} high`, color: "var(--pg-high)", shape: "triangle" as const },
      { key: "medium", count: mediumCount, label: `${mediumCount} medium`, color: "var(--pg-medium)", shape: "square" as const },
      { key: "low", count: lowCount, label: `${lowCount} low`, color: "var(--pg-low)", shape: "circle" as const },
    ];
    let cumPct = 0;
    return defs.map((s) => {
      const pct = (s.count / totalOpenForBar) * 100;
      const startPct = cumPct;
      if (s.count > 0) cumPct += pct;
      return {
        ...s,
        pct,
        startPct,
      };
    });
  }, [criticalCount, highCount, lowCount, mediumCount, totalOpenForBar]);

  const nonZeroSegments = barSegments.filter((s) => s.count > 0);
  const lastNonZeroStart =
    nonZeroSegments.length > 0 ? nonZeroSegments[nonZeroSegments.length - 1].startPct : 0;
  const canAlignLegendToSegments =
    nonZeroSegments.length > 0 &&
    nonZeroSegments.every((s) => s.pct >= 18) &&
    !(lowCount === 0 && lastNonZeroStart > 80);

  const pipelineRiskRows = useMemo(
    () => groupPipelineRiskSummaries(scopedPipelines, events),
    [events, scopedPipelines]
  );

  const recentDecisions = useMemo(
    () =>
      [...auditLogs]
        .sort((a, b) => {
          const ta = Date.parse(a.changed_at || "") || 0;
          const tb = Date.parse(b.changed_at || "") || 0;
          return tb - ta;
        })
        .slice(0, 3),
    [auditLogs]
  );

  // Run risk chart only when >= 5 real recorded date points exist (DESIGN.md & brief §2.5)
  const chartData = useMemo(() => {
    const byDay = new Map<string, { sum: number; count: number; ts: number }>();
    for (const evt of events) {
      const rawDate = evt.timestamp || evt.created_at;
      const ms = rawDate ? Date.parse(rawDate) : NaN;
      if (Number.isNaN(ms)) continue;
      const d = new Date(ms);
      const dayKey = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}-${String(d.getUTCDate()).padStart(2, "0")}`;
      const existing = byDay.get(dayKey);
      if (existing) {
        existing.sum += evt.risk_score;
        existing.count += 1;
      } else {
        byDay.set(dayKey, { sum: evt.risk_score, count: 1, ts: ms });
      }
    }
    return Array.from(byDay.entries())
      .sort((a, b) => a[1].ts - b[1].ts)
      .slice(-14)
      .map(([day, agg]) => ({
        day: day.slice(5),
        risk: Math.round(agg.sum / agg.count),
      }));
  }, [events]);

  const handleMarkResolved = async (evt: ApiSecurityEvent) => {
    const prev = (evt.status || "OPEN") as "OPEN" | "INVESTIGATING" | "RESOLVED" | "FALSE_POSITIVE";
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
    } catch (err) {
      pushToast({
        message: err instanceof Error ? err.message : "Failed to update finding status.",
        tone: "critical",
      });
    } finally {
      setResolvingId(null);
    }
  };

  const activeFinding = selectedFindingId
    ? events.find((e) => e.event_id === selectedFindingId) ?? null
    : null;

  // First-run onboarding state when zero pipelines are registered
  if (pipelinesQuery.isSuccess && pipelines.length === 0) {
    return (
      <div className="max-w-[720px] space-y-6">
        <Panel>
          <div className="space-y-5">
            <div>
              <h2 className="pg-headline-md text-[var(--pg-text)] m-0">
                Connect your first repository
              </h2>
              <p className="pg-body-sm text-[var(--pg-text-muted)] mt-1 m-0">
                Once connected, PipelineGuard inspects workflow triggers, secret patterns, and build digests.
              </p>
            </div>

            <ConnectRepositoryForm
              compactIntro
              onSuccess={(id) => {
                pushToast({
                  message: `Repository connected (${id}). Scanning CI workflows…`,
                  tone: "pass",
                });
                navigate("/app/pipelines");
              }}
            />

            <div className="pt-4 border-t border-[var(--pg-line)]">
              <div className="pg-label-sm text-[var(--pg-text-muted)] mb-2">
                Automated scan pipeline
              </div>
              <ol className="m-0 pl-4 space-y-1 pg-body-sm text-[var(--pg-text-muted)]">
                <li>Resolves your default branch commit SHA via GitHub REST API</li>
                <li>Scans `.github/workflows/*.yml` and CI configs in memory (never executes code)</li>
                <li>Records SHA-pinned findings, run risk score, and scan audit status</li>
              </ol>
            </div>
          </div>
        </Panel>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {(eventsQuery.isError || pipelinesQuery.isError) && (
        <ErrorPanel
          message={
            eventsQuery.error instanceof Error
              ? eventsQuery.error.message
              : "Unable to load overview telemetry."
          }
          requestId={eventsQuery.error instanceof ApiError ? eventsQuery.error.requestId : null}
          onRetry={() => {
            eventsQuery.refetch();
            pipelinesQuery.refetch();
          }}
        />
      )}

      {selectedPipelineMeta?.last_scan_status === "failed" && selectedPipelineMeta.last_scan_error && (
        <ErrorPanel
          message={`Latest scan failed for ${selectedPipelineMeta.pipeline_id}: ${selectedPipelineMeta.last_scan_error}`}
          onRetry={() => pipelinesQuery.refetch()}
        />
      )}

      {selectedPipelineMeta?.last_scan_status === "done" &&
        (selectedPipelineMeta.last_scan_files ?? 0) === 0 && (
          <div
            role="status"
            className="rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-raised)] px-4 py-3 text-[13px] text-[var(--pg-text-muted)]"
          >
            {selectedPipelineMeta.pipeline_id}: No CI files found in `.github/workflows` or supported CI configs.
          </div>
        )}

      {/* Cardless Posture Block + Full-Width Stacked Severity Bar */}
      <section aria-label="Security posture summary" className="space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
          <div className="min-w-0 space-y-1.5">
            <h2 className="text-[24px] sm:text-[28px] leading-[1.2] font-semibold tracking-[-0.02em] text-[var(--pg-text)] m-0">
              {criticalCount > 0
                ? `${criticalCount} critical finding${criticalCount === 1 ? "" : "s"} ${
                    criticalCount === 1 ? "is" : "are"
                  } open across ${Math.max(1, criticalPipelinesCount)} pipeline${
                    criticalPipelinesCount === 1 ? "" : "s"
                  }.`
                : openEvents.length > 0
                ? `${openEvents.length} open finding${openEvents.length === 1 ? "" : "s"} across ${Math.max(
                    1,
                    openPipelinesCount
                  )} pipeline${openPipelinesCount === 1 ? "" : "s"}.`
                : selectedPipelineMeta
                ? selectedPipelineMeta.last_scan_status === "failed"
                  ? `Latest scan failed for ${selectedPipelineMeta.pipeline_id}.`
                  : selectedPipelineMeta.last_scan_status === "queued" ||
                    selectedPipelineMeta.last_scan_status === "running"
                  ? `Scanning ${selectedPipelineMeta.pipeline_id}…`
                  : selectedPipelineMeta.last_scan_status === "done" &&
                    (selectedPipelineMeta.last_scan_files ?? 0) === 0
                  ? `No CI files found in ${selectedPipelineMeta.pipeline_id}.`
                  : selectedPipelineMeta.last_scan_status === "never"
                  ? `${selectedPipelineMeta.pipeline_id} has not been scanned yet.`
                  : `${selectedPipelineMeta.pipeline_id} passed workflow checks (${selectedPipelineMeta.last_scan_files ?? 0} files scanned).`
                : `No open findings across ${pipelines.length} connected pipeline${pipelines.length === 1 ? "" : "s"}.`}
            </h2>
            <p className="text-[15px] leading-[1.5] text-[var(--pg-text-muted)] m-0">
              {oldestSentence}
            </p>
          </div>

        </div>
        <dl className="pg-kpis" aria-label="Pipeline metrics">
          <OverviewMetric label="Open findings" dates={openEvents.map((item) => item.timestamp ?? item.created_at)} now={metricsDate} />
          <OverviewMetric label={selectedPipelineId ? "Selected pipeline" : "Connected pipelines"} dates={scopedPipelines.map((item) => item.created_at)} now={metricsDate} />
          <OverviewMetric label="Recorded runs" dates={runs.map((item) => item.started_at ?? item.created_at)} now={metricsDate} />
          <OverviewMetric label="Open critical" dates={openEvents.filter((item) => item.severity.toUpperCase() === "CRITICAL").map((item) => item.timestamp ?? item.created_at)} now={metricsDate} />
        </dl>

        {/* Stacked severity bar + legend */}
        <div className="space-y-2.5">
          <div
            className="w-full h-3 rounded-[6px] overflow-hidden flex gap-0.5 bg-[var(--pg-raised)]"
            role="img"
            aria-label={`Open severity distribution: ${criticalCount} critical, ${highCount} high, ${mediumCount} medium, ${lowCount} low`}
          >
            {nonZeroSegments.map((seg) => (
              <div
                key={seg.key}
                style={{
                  width: `${seg.pct}%`,
                  backgroundColor: seg.color,
                }}
              />
            ))}
          </div>

          {canAlignLegendToSegments ? (
            <div className="hidden md:block relative h-5 text-[13px] font-medium">
              {nonZeroSegments.map((seg) => (
                <div
                  key={seg.key}
                  style={{ left: `${seg.startPct}%` }}
                  className="absolute top-0 flex items-center gap-1.5"
                >
                  <span style={{ color: seg.color }}>
                    <SeverityShapeIcon shape={seg.shape} />
                  </span>
                  <span className="text-[var(--pg-text)] pg-tnum whitespace-nowrap">
                    {seg.label}
                  </span>
                </div>
              ))}
              {lowCount === 0 && (
                <div className="absolute top-0 right-0 flex items-center gap-1.5 text-[var(--pg-text-muted)]">
                  <span style={{ color: "var(--pg-low)" }}>
                    <SeverityShapeIcon shape="circle" />
                  </span>
                  <span className="pg-tnum whitespace-nowrap">0 low</span>
                </div>
              )}
            </div>
          ) : null}

          <div
            className={`${
              canAlignLegendToSegments ? "md:hidden" : ""
            } flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] font-medium`}
          >
            {barSegments.map((seg) => (
              <div key={seg.key} className="flex items-center gap-1.5">
                <span style={{ color: seg.color }}>
                  <SeverityShapeIcon shape={seg.shape} />
                </span>
                <span
                  className={
                    seg.count > 0
                      ? "text-[var(--pg-text)] pg-tnum"
                      : "text-[var(--pg-text-muted)] pg-tnum"
                  }
                >
                  {seg.label}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Main 8/4 Desktop Split: Needs attention (8 cols) | Pipeline risk + Recent decisions (4 cols) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <div className="xl:col-span-8 min-w-0">
          <NeedsAttentionQueue
            rankedEvents={ranked}
            loading={eventsQuery.isLoading}
            focusedIndex={focusedIndex}
            resolvingId={resolvingId}
            onSelectFinding={openDrawer}
            onMarkResolved={handleMarkResolved}
            onConnectRepository={() => openConnectDialog(null)}
          />
        </div>

        <div className="xl:col-span-4 space-y-6 min-w-0">
          <Panel className="space-y-4">
            <div>
              <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
                Pipeline risk against the gate
              </h2>
              <p className="text-[13px] leading-[1.4] text-[var(--pg-text-muted)] m-0 mt-0.5">
                Highest finding score per pipeline
              </p>
            </div>

            {pipelinesQuery.isLoading || eventsQuery.isLoading ? (
              <div className="space-y-3">
                {[1, 2, 3].map((i) => (
                  <div key={i} className="space-y-1.5">
                    <Skeleton width="55%" height="14px" />
                    <Skeleton width="100%" height="8px" />
                  </div>
                ))}
              </div>
            ) : (
              <PipelineRiskList
                rows={pipelineRiskRows.slice(0, 5)}
                threshold={CI_GATE_THRESHOLD}
              />
            )}

            {scopedPipelines.length > 5 && (
              <div className="pt-1">
                <NavLink
                  to="/app/pipelines"
                  className="text-[13px] font-medium text-[var(--pg-primary)] hover:underline no-underline"
                >
                  View all pipelines
                </NavLink>
              </div>
            )}
          </Panel>

          <Panel className="space-y-2.5">
            <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
              Recent decisions
            </h2>

            {auditQuery.isLoading ? (
              <div className="space-y-2.5 pt-1">
                {[1, 2, 3].map((i) => (
                  <Skeleton key={i} width="100%" height="20px" />
                ))}
              </div>
            ) : recentDecisions.length === 0 ? (
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 pt-1">
                No audit decisions recorded yet.
              </p>
            ) : (
              <DecisionList
                entries={recentDecisions}
                onSelectEvent={(id) => {
                  if (events.some((e) => e.event_id === id)) {
                    openDrawer(id);
                  } else {
                    navigate("/app/audit");
                  }
                }}
              />
            )}

            <div className="pt-1">
              <NavLink
                to="/app/audit"
                className="text-[13px] font-medium text-[var(--pg-primary)] hover:underline no-underline"
              >
                Open audit log
              </NavLink>
            </div>
          </Panel>
        </div>
      </div>

      {chartData.length >= 2 ? (
        <Panel data-run-risk-chart="true" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">
                Run risk by date
              </h2>
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-0.5">
                Mean risk score across recorded findings against the {CI_GATE_THRESHOLD}-point CI gate threshold.
              </p>
            </div>
            <div className="pg-data-md text-[var(--pg-text-muted)]">
              Start {chartData[0].risk}/100 · Latest {chartData[chartData.length - 1].risk}/100
            </div>
          </div>

          <DeferredRiskTrend data={chartData} />
        </Panel>
      ) : (
        <Panel className="space-y-2">
          <h2 className="pg-headline-sm">Run risk by date</h2>
          {eventsQuery.isLoading ? <Skeleton height="120px" /> :
            <p className="pg-body-sm pg-muted">The trend appears after findings are recorded on two different dates.</p>}
        </Panel>
      )}

      <Panel className="space-y-4">
        <div className="flex flex-wrap justify-between items-center gap-2">
          <h2 className="pg-headline-sm">Recent runs</h2>
          <NavLink to="/app/runs" className="pg-label-md text-[var(--pg-primary)]">View runs</NavLink>
        </div>
        {runsQuery.isLoading ? <Skeleton height="72px" /> : runsQuery.isError ? (
          <ErrorPanel message="Recent runs could not be loaded." onRetry={() => runsQuery.refetch()} />
        ) : runs.length === 0 ? (
          <p className="pg-body-sm pg-muted">Runs appear after CI sends execution records.</p>
        ) : (
          <div className="pg-table-wrap">
            <table className="w-full text-left pg-body-sm">
              <thead className="pg-muted"><tr><th scope="col" className="py-2">Run</th>
                <th scope="col">Pipeline</th><th scope="col">Status</th></tr></thead>
              <tbody>{runs.slice(0, 5).map((run) => (
                <tr key={run.id} className="border-t border-[var(--pg-line)]">
                  <td className="py-2 pr-2 pg-code-sm break-all">{run.run_id}</td>
                  <td className="pr-2 break-all">{pipelines.find((pipeline) => pipeline.id === run.pipeline_id)?.pipeline_id ?? run.pipeline_id}</td>
                  <td>{run.status}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>

      <FindingDrawer
        finding={activeFinding}
        auditLogs={auditLogs}
        onClose={closeDrawer}
        pending={statusMutation.isPending}
        onStatusChange={async (eventId, nextStatus, prev) => {
          await statusMutation.mutateAsync({
            eventId,
            status: nextStatus,
            previousStatus: prev,
          });
        }}
      />
    </div>
  );
}
