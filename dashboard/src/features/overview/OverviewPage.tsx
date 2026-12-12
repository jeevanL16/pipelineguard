import { CI_GATE_THRESHOLD } from "../../rules/analyzer";
import { Badge } from "../../ui/Badge";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { OverviewMetric } from "./OverviewMetric";
import { NavLink, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import {
  DecisionList,
  ErrorPanel,
  LocalTime,
  Panel,
  Skeleton,
  useToast,
} from "../../ui";
import { SeverityShapeIcon } from "../../ui/Badge";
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
  inferRuleForEvent,
  groupTriageFindings,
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
  const tiers = useMemo(() => groupTriageFindings(ranked, CI_GATE_THRESHOLD), [ranked]);
  const visibleQueue = useMemo(() => tiers.flatMap((tier) => tier.events.slice(0, 5)), [tiers]);

  useEffect(() => {
    const target = visibleQueue[focusedIndex];
    if (!target) return;
    const row = document.querySelector<HTMLElement>(`[data-triage-event="${CSS.escape(target.event_id)}"] button`);
    row?.focus();
  }, [focusedIndex, visibleQueue]);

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
  const barSegments = [
    { key: "critical", count: criticalCount, shape: "diamond" },
    { key: "high", count: highCount, shape: "triangle" },
    { key: "medium", count: mediumCount, shape: "square" },
    { key: "low", count: lowCount, shape: "circle" },
  ] as const;
  const topRules = countFindings(openEvents, (event) =>
    inferRuleForEvent(event)?.id ?? (/^PG-/.test(event.event_type) ? event.event_type : null));
  const workflowFiles = countFindings(openEvents, (event) => event.file_path);
  const scanRuns = new Map<number, (typeof runs)[number]>();
  const pipelinesById = new Map(scopedPipelines.map((pipeline) => [pipeline.id, pipeline]));
  for (const run of runs) {
    const pipeline = pipelinesById.get(run.pipeline_id);
    if (!pipeline || pipeline.last_scan_status !== "done" || !pipeline.last_scan_ref ||
      !run.run_id.startsWith(`scan-${pipeline.last_scan_ref.slice(0, 8)}-`) ||
      typeof run.risk_score !== "number") continue;
    const recorded = scanRuns.get(run.pipeline_id);
    if (!recorded || run.id > recorded.id) scanRuns.set(run.pipeline_id, run);
  }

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
                  : `No open findings for ${selectedPipelineMeta.pipeline_id}.`
                : `No open findings across ${pipelines.length} connected pipeline${pipelines.length === 1 ? "" : "s"}.`}
            </h2>
            <p className="text-[15px] leading-[1.5] text-[var(--pg-text-muted)] m-0">
              {oldestSentence}
            </p>
          </div>

        </div>
        <dl className="pg-kpis" aria-label="Pipeline metrics">
          <OverviewMetric label="Open findings" value={eventsQuery.isSuccess ? openEvents.length : null} />
          <OverviewMetric label={selectedPipelineId ? "Selected pipelines" : "Connected pipelines"} value={pipelinesQuery.isSuccess ? scopedPipelines.length : null} />
          <OverviewMetric label="Recorded runs" value={runsQuery.isSuccess ? runs.length : null} />
          <OverviewMetric label="Open critical" value={eventsQuery.isSuccess ? criticalCount : null} />
        </dl>

        <div className="space-y-2">
          <div className="pg-scale-track flex h-2 overflow-hidden rounded-[4px] bg-[var(--pg-raised)]" data-motion-scope aria-hidden="true">
            {barSegments.map(({ key, count }) => count > 0 && (
              <span key={key} style={{ flexGrow: count, backgroundColor: `var(--pg-${key})` }} />
            ))}
          </div>
          <ul aria-label="Open severity distribution" className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
            {barSegments.map(({ key, count, shape }) => (
              <li key={key} className="flex items-center gap-1.5">
                <span style={{ color: `var(--pg-${key})` }}><SeverityShapeIcon shape={shape} /></span>
                <span><span className="pg-mono pg-tnum">{count}</span> {key}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* Main 8/4 Desktop Split: Needs attention (8 cols) | Pipeline risk + Recent decisions (4 cols) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <div className="xl:col-span-8 min-w-0">
          <NeedsAttentionQueue
            tiers={tiers}
            visibleQueue={visibleQueue}
            loading={eventsQuery.isLoading}
            focusedIndex={focusedIndex}
            resolvingId={resolvingId}
            onSelectFinding={openDrawer}
            onMarkResolved={handleMarkResolved}
            onConnectRepository={() => openConnectDialog(null)}
          />
        </div>

        <div className="xl:col-span-4 space-y-6 min-w-0">
          <Panel className="space-y-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="pg-headline-sm">Pipeline gates</h2>
              <p className="pg-body-sm pg-muted">Blocks at <span className="pg-mono pg-gate-text">{CI_GATE_THRESHOLD}/100</span> or higher</p>
            </div>
            {pipelinesQuery.isLoading || runsQuery.isLoading ? <Skeleton height="72px" /> :
              runsQuery.isError ? <ErrorPanel message="Scan runs could not be loaded." onRetry={() => runsQuery.refetch()} /> :
              <ul className="divide-y divide-[var(--pg-line)]" aria-label="Gate status across pipelines">
                {scopedPipelines.map((pipeline) => {
                  const score = scanRuns.get(pipeline.id)?.risk_score;
                  const blocked = typeof score === "number" && score >= CI_GATE_THRESHOLD;
                  const hasScore = typeof score === "number";
                  return <li key={pipeline.id} className="grid gap-x-4 gap-y-1 py-2 sm:grid-cols-[minmax(0,1fr)_auto]">
                    <NavLink className="self-center break-all pg-code-sm text-[var(--pg-primary)] hover:underline"
                      to={`/app/findings?pipeline=${encodeURIComponent(pipeline.pipeline_id)}`}>{pipeline.pipeline_id}</NavLink>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      {hasScore ? <><Badge severity={blocked ? "CRITICAL" : "PASS"} label={blocked ? "BLOCK" : "PASS"} />
                        <span className="pg-code-sm pg-tnum">{score}/100</span></> :
                        <span className="pg-body-sm pg-muted">No completed scan score</span>}
                      {pipeline.last_scan_at && (
                        <LocalTime
                          iso={pipeline.last_scan_at}
                          mode="relative"
                          className="pg-body-sm pg-muted"
                        />
                      )}
                      {pipeline.last_scan_ref && <code className="pg-code-sm pg-muted"
                        title={pipeline.last_scan_ref}>{pipeline.last_scan_ref.slice(0, 8)}</code>}
                    </div>
                    {hasScore && <div className="pg-stage-gauge sm:col-span-2 pg-scale-track" data-motion-scope aria-hidden="true">
                      <span key={score} style={{ width: `${score}%`, background: `var(--pg-${blocked ? "critical" : "pass"})` }} />
                      <b style={{ left: `${CI_GATE_THRESHOLD}%` }} />
                    </div>}
                  </li>;
                })}
              </ul>}
          </Panel>

          <FindingBreakdown heading="Top open rules" rows={topRules} empty="No open findings with a rule ID." />
          <FindingBreakdown heading="Open findings by workflow file" rows={workflowFiles} empty="No open findings with a recorded file path." />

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

function countFindings(events: readonly ApiSecurityEvent[], getKey: (event: ApiSecurityEvent) => string | null | undefined) {
  const counts = new Map<string, number>();
  for (const event of events) {
    const key = getKey(event);
    if (key) counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return [...counts].sort(([a, countA], [b, countB]) => countB - countA || a.localeCompare(b)).slice(0, 5);
}

function FindingBreakdown({ heading, rows, empty }: { heading: string; rows: [string, number][]; empty: string }) {
  return <Panel className="space-y-2">
    <h2 className="pg-headline-sm">{heading}</h2>
    {rows.length ? <ul className="divide-y divide-[var(--pg-line)]">
      {rows.map(([key, count]) => <li className="flex justify-between gap-3 py-1.5" key={key}>
        <code className="min-w-0 break-all pg-code-sm">{key}</code>
        <span className="pg-code-sm pg-tnum pg-muted">{count}</span>
      </li>)}
    </ul> : <p className="pg-body-sm pg-muted">{empty}</p>}
  </Panel>;
}
