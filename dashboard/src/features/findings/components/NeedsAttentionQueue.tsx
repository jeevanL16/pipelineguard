import React from "react";
import { EmptyState, Panel, SeverityEdgeRow, Skeleton } from "../../../ui";
import type { ApiSecurityEvent } from "../../../services/api";
import {
  formatShortAge,
  inferRuleForEvent,
  splitFindingDescription,
} from "../utils";
import { FeaturedFindingCard } from "./FeaturedFindingCard";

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
      ) : !featured ? (
        <div className="px-5 pb-5">
          <EmptyState
            title="No open findings"
            description="Open findings will appear here after a scan records them."
            actionLabel={onConnectRepository ? "Connect repository" : undefined}
            onAction={onConnectRepository}
          />
        </div>
      ) : (
        <div className="pg-stagger" data-motion-scope>
          <FeaturedFindingCard
            finding={featured}
            focused={focusedIndex === 0}
            resolving={resolvingId === featured.event_id}
            onOpenEvidence={onSelectFinding}
            onMarkResolved={onMarkResolved}
            className="mx-4 sm:mx-5 mb-3"
          />

          {secondary.length > 0 && (
            <ul data-motion-scope className="pg-stagger m-0 p-0 list-none divide-y divide-[var(--pg-line)] border-t border-[var(--pg-line)]">
              {secondary.map((evt, idx) => {
                const rule = inferRuleForEvent(evt);
                const split = splitFindingDescription(evt);
                const ts = evt.timestamp || evt.created_at;
                return (
                  <li key={evt.event_id} style={{ "--pg-order": idx + 1 } as React.CSSProperties}>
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
        </div>
      )}
    </Panel>
  );
}
