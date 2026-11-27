import React, { useMemo, useRef, useState } from "react";
import { NavLink, useOutletContext } from "react-router-dom";
import { m } from "motion/react";
import { GitBranch, GitFork, Globe } from "lucide-react";
import { Badge, Button, EmptyState, ErrorPanel, MonoChip, Panel, Skeleton } from "../../ui";
import { SeverityShapeIcon } from "../../ui/Badge";
import { CI_GATE_THRESHOLD } from "../../rules/analyzer";
import { getSeverityMeta } from "../../rules/severity";
import { ApiError } from "../../services/api";
import { useFindingsQuery } from "../findings/queries";
import { formatIsoDate, groupPipelineRiskSummaries } from "../findings/utils";
import { usePipelinesQuery } from "./queries";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import { MOTION } from "../../motion/motion";
import { RECENT_CONNECTED_KEY } from "./components/ConnectRepositoryDialog";

const FIRST_SCAN_STEPS = [
  "Queued",
  "Reading workflows",
  "Applying rules",
  "Recorded",
] as const;

export function PipelinesPage() {
  const { openConnectDialog } = useOutletContext<DashboardOutletContext>();
  const pipelinesQuery = usePipelinesQuery();
  const eventsQuery = useFindingsQuery();
  const connectBtnRef = useRef<HTMLButtonElement | null>(null);
  const [recentConnectedId] = useState<string | null>(() => {
    try {
      return sessionStorage.getItem(RECENT_CONNECTED_KEY);
    } catch {
      return null;
    }
  });

  const pipelines = pipelinesQuery.data ?? [];
  const events = eventsQuery.data ?? [];

  const pipelineById = useMemo(
    () => new Map(pipelines.map((p) => [p.pipeline_id, p])),
    [pipelines]
  );

  const riskRows = useMemo(
    () => groupPipelineRiskSummaries(pipelines, events),
    [events, pipelines]
  );

  return (
    <div className="max-w-[1160px] space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
            Connected repositories ranked by worst open finding risk against the {CI_GATE_THRESHOLD}-point CI gate.
          </p>
        </div>

        <Button
          ref={connectBtnRef}
          variant="primary"
          onClick={() => openConnectDialog(connectBtnRef.current)}
        >
          Connect repository
        </Button>
      </div>

      {pipelinesQuery.isError && (
        <ErrorPanel
          message={
            pipelinesQuery.error instanceof Error
              ? pipelinesQuery.error.message
              : "Failed to load pipelines."
          }
          requestId={
            pipelinesQuery.error instanceof ApiError
              ? pipelinesQuery.error.requestId
              : null
          }
          onRetry={() => pipelinesQuery.refetch()}
        />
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
          title="No pipelines yet"
          description="No pipelines yet. Connect a repository to start scanning its workflows."
          actionLabel="Connect repository"
          onAction={() => openConnectDialog(connectBtnRef.current)}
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
            const repoText = pipe?.repository || "Local repository";

            return (
              <m.div key={summary.pipelineId} layout transition={MOTION.surfaceEnter}>
                <Panel padding="none" className="h-full overflow-hidden flex">
                  {/* 3px severity / pass edge */}
                  <div
                    aria-hidden="true"
                    className="w-[3px] shrink-0"
                    style={{ backgroundColor: meta.fgVar }}
                  />

                  <div className="flex-1 min-w-0 p-5 flex flex-col justify-between gap-4">
                    <div className="space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 flex items-center gap-2">
                          <GitBranch
                            size={15}
                            strokeWidth={1.5}
                            className="text-[var(--pg-text-muted)] shrink-0"
                          />
                          <MonoChip title={summary.pipelineId}>{summary.pipelineId}</MonoChip>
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
                            {isClean ? "Gate check" : "Max open score"}
                          </span>
                          <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--pg-text)] pg-tnum">
                            <span style={{ color: meta.fgVar }}>
                              <SeverityShapeIcon shape={meta.shape} />
                            </span>
                            {isClean ? `Clean · Gate ${CI_GATE_THRESHOLD}` : `${summary.maxScore} / 100`}
                          </span>
                        </div>
                        <div className="relative h-2 w-full rounded-[4px] bg-[var(--pg-raised)] overflow-hidden">
                          <span
                            aria-hidden="true"
                            className="absolute top-0 bottom-0 w-px border-l border-dashed border-[var(--pg-line-strong)] z-10"
                            style={{ left: `${CI_GATE_THRESHOLD}%` }}
                          />
                          {barPct > 0 && (
                            <div
                              className="h-full rounded-[4px]"
                              style={{
                                width: `${barPct}%`,
                                backgroundColor: meta.fgVar,
                              }}
                            />
                          )}
                        </div>
                      </div>

                      {recentConnectedId === summary.pipelineId && (
                        <div className="pt-2 border-t border-[var(--pg-line)] flex flex-wrap gap-2">
                          {FIRST_SCAN_STEPS.map((step) => (
                            <span
                              key={step}
                              className="inline-flex items-center gap-1 pg-label-sm text-[var(--pg-pass)]"
                            >
                              <SeverityShapeIcon shape="check" />
                              {step}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="pt-3 border-t border-[var(--pg-line)] flex items-center justify-between gap-2 text-[12px] text-[var(--pg-text-muted)]">
                      <span className="inline-flex items-center gap-1.5 pg-mono">
                        <GitFork size={14} strokeWidth={1.5} />
                        {pipe?.branch || "main"}
                      </span>
                      <div className="flex items-center gap-3">
                        <span className="pg-tnum">{formatIsoDate(pipe?.created_at)}</span>
                        {!isClean && (
                          <NavLink
                            to="/app/findings"
                            className="font-medium text-[var(--pg-primary)] hover:underline no-underline"
                          >
                            View findings
                          </NavLink>
                        )}
                      </div>
                    </div>
                  </div>
                </Panel>
              </m.div>
            );
          })}
        </div>
      )}
    </div>
  );
}
