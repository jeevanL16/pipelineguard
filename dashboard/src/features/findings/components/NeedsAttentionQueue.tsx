import React from "react";
import {
  Badge,
  Button,
  EmptyState,
  EvidenceCodePanel,
  MonoChip,
  Panel,
  SeverityEdgeRow,
  Skeleton,
} from "../../../ui";
import { getSeverityMeta } from "../../../rules/severity";
import type { ApiSecurityEvent } from "../../../services/api";
import {
  formatOpenDurationPhrase,
  formatShortAge,
  inferRuleForEvent,
  splitFindingDescription,
} from "../utils";

export function NeedsAttentionQueue({
  rankedEvents,
  loading,
  focusedIndex,
  resolvingId,
  onSelectFinding,
  onMarkResolved,
  onConnectRepository,
}: {
  rankedEvents: readonly ApiSecurityEvent[];
  loading: boolean;
  focusedIndex?: number;
  resolvingId?: string | null;
  onSelectFinding: (eventId: string) => void;
  onMarkResolved?: (evt: ApiSecurityEvent) => void;
  onConnectRepository?: () => void;
}) {
  const featured = rankedEvents[0] ?? null;
  const secondary = rankedEvents.slice(1, 5);

  const featuredRule = featured ? inferRuleForEvent(featured) : null;
  const featuredMeta = featured ? getSeverityMeta(featured.severity) : null;
  const featuredSplit = featured ? splitFindingDescription(featured) : null;

  return (
    <Panel padding="none" className="overflow-hidden">
      <div className="px-5 py-4 flex items-baseline justify-between gap-4">
        <div>
          <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
            Needs attention
          </h2>
          <p className="text-[13px] leading-[1.4] text-[var(--pg-text-muted)] m-0 mt-0.5">
            Ordered by severity, then age
          </p>
        </div>
        <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum shrink-0">
          {rankedEvents.length} open
        </span>
      </div>

      {loading ? (
        <div className="px-5 pb-5 space-y-4">
          <div className="rounded-[10px] border border-[var(--pg-line)] bg-[var(--pg-raised)]/40 p-5 space-y-3">
            <Skeleton width="42%" height="22px" />
            <Skeleton width="78%" height="22px" />
            <Skeleton width="100%" height="42px" />
          </div>
          {[1, 2, 3].map((i) => (
            <div key={i} className="flex items-center justify-between gap-4 py-2">
              <div className="flex items-center gap-3 flex-1">
                <Skeleton width="72px" height="22px" />
                <Skeleton width="62%" height="18px" />
              </div>
              <Skeleton width="60px" height="16px" />
            </div>
          ))}
        </div>
      ) : !featured || !featuredMeta || !featuredSplit ? (
        <div className="px-5 pb-5">
          <EmptyState
            title="No open findings"
            description="All connected pipelines pass current workflow, secret, and artifact checks."
            actionLabel={onConnectRepository ? "Connect repository" : undefined}
            onAction={onConnectRepository}
          />
        </div>
      ) : (
        <>
          {/* Featured top item with offending line evidence */}
          <div
            data-featured-row="true"
            data-active={focusedIndex === 0 || undefined}
            className={`mx-4 sm:mx-5 mb-3 rounded-[10px] overflow-hidden relative flex transition-shadow ${
              focusedIndex === 0 ? "ring-2 ring-[var(--pg-primary)]" : ""
            }`}
            style={{ backgroundColor: featuredMeta.tintVar }}
          >
            <div
              aria-hidden="true"
              className="w-[4px] shrink-0"
              style={{ backgroundColor: featuredMeta.fgVar }}
            />

            <div className="flex-1 min-w-0 p-4 sm:p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <Badge severity={featured.severity} className="bg-[var(--pg-panel)]" />
                  <span className="pg-code-sm text-[13px] font-medium text-[var(--pg-text-muted)]">
                    {featuredRule?.id ?? featured.event_id}
                  </span>
                </div>
                <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum">
                  {formatOpenDurationPhrase(featured.timestamp || featured.created_at)}
                </span>
              </div>

              <h3 className="text-[17px] sm:text-[18px] leading-[1.35] font-semibold text-[var(--pg-text)] m-0">
                {featuredSplit.headline}
              </h3>

              <div>
                <MonoChip>{featured.pipeline_id || "global"}</MonoChip>
              </div>

              {featuredSplit.snippet && (
                <EvidenceCodePanel
                  snippet={featuredSplit.snippet}
                  severity={featured.severity}
                />
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <Button
                    variant="primary"
                    size="compact"
                    onClick={() => onSelectFinding(featured.event_id)}
                  >
                    Open evidence
                  </Button>
                  {onMarkResolved && (
                    <Button
                      variant="secondary"
                      size="compact"
                      pending={resolvingId === featured.event_id}
                      pendingText="Resolving…"
                      onClick={() => onMarkResolved(featured)}
                    >
                      Mark resolved
                    </Button>
                  )}
                </div>

                <span className="hidden sm:inline text-[12px] text-[var(--pg-text-muted)]">
                  J and K move, Enter opens
                </span>
              </div>
            </div>
          </div>

          {/* Compact two-line secondary rows */}
          {secondary.length > 0 && (
            <ul className="m-0 p-0 list-none divide-y divide-[var(--pg-line)] border-t border-[var(--pg-line)]">
              {secondary.map((evt, idx) => {
                const rule = inferRuleForEvent(evt);
                const split = splitFindingDescription(evt);
                const ts = evt.timestamp || evt.created_at;
                return (
                  <li key={evt.event_id}>
                    <SeverityEdgeRow
                      severity={evt.severity}
                      title={split.headline}
                      ruleOrEventId={rule?.id ?? evt.event_id}
                      pipelineId={evt.pipeline_id}
                      ageLabel={formatShortAge(ts)}
                      timestamp={ts}
                      active={focusedIndex === idx + 1}
                      onClick={() => onSelectFinding(evt.event_id)}
                    />
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </Panel>
  );
}
