import React from "react";
import { NavLink } from "react-router-dom";
import { EmptyState, Panel, SeverityEdgeRow, Skeleton } from "../../../ui";
import type { ApiSecurityEvent } from "../../../services/api";
import { formatShortAge, inferRuleForEvent, splitFindingDescription, type TriageTier } from "../utils";
import { FeaturedFindingCard } from "./FeaturedFindingCard";

export function NeedsAttentionQueue({
  tiers, visibleQueue, loading, focusedIndex, resolvingId, onSelectFinding, onMarkResolved, onConnectRepository,
}: {
  tiers: TriageTier[];
  visibleQueue: readonly ApiSecurityEvent[];
  loading: boolean;
  focusedIndex?: number;
  resolvingId?: string | null;
  onSelectFinding: (eventId: string) => void;
  onMarkResolved?: (evt: ApiSecurityEvent) => void;
  onConnectRepository?: () => void;
}) {
  const count = tiers.reduce((total, tier) => total + tier.events.length, 0);
  const focused = focusedIndex == null ? undefined : visibleQueue[focusedIndex]?.event_id;

  return <Panel padding="none" className="overflow-hidden">
    <header className="px-4 py-3 flex items-baseline justify-between gap-4">
      <div><h2 className="pg-headline-sm">Triage queue</h2>
        <p className="pg-body-sm pg-muted">Inspect gate-blocking and higher-severity findings first.</p></div>
      {count > 0 && <span className="pg-code-sm pg-muted shrink-0">{count} open</span>}
    </header>

    {loading ? <div className="px-4 pb-4 space-y-2">
      <Skeleton width="70%" height="22px" /><Skeleton width="100%" height="48px" /><Skeleton width="90%" height="40px" />
    </div> : count === 0 ? <div className="px-4 pb-4"><EmptyState title="No open findings"
      description="Connect a repository or scan an existing pipeline to collect findings."
      actionLabel={onConnectRepository ? "Connect repository" : undefined} onAction={onConnectRepository} />
    </div> : tiers.map((tier) => (
      <section key={tier.id} className="border-t border-[var(--pg-line)]" aria-label={tier.name}>
        <div className="px-4 pt-3 pb-2 flex items-baseline justify-between gap-3">
          <h3 className="pg-label-md">{tier.name}</h3><span className="pg-code-sm pg-muted">{tier.events.length}</span>
        </div>
        {tier.events.length ? <ul data-motion-scope className="pg-stagger divide-y divide-[var(--pg-line)]">
          {tier.events.slice(0, 5).map((event, index) => {
            const rule = inferRuleForEvent(event);
            const timestamp = event.timestamp || event.created_at;
            return <li key={event.event_id} data-triage-event={event.event_id}
              style={{ "--pg-order": index } as React.CSSProperties}>
              {tier.id === "now" && index === 0 ? <FeaturedFindingCard
                finding={event} focused={focused === event.event_id} resolving={resolvingId === event.event_id}
                onOpenEvidence={onSelectFinding} onMarkResolved={onMarkResolved} className="mx-3 mb-2"
              /> : <SeverityEdgeRow severity={event.severity} title={splitFindingDescription(event).headline}
                ruleOrEventId={rule?.id ?? event.event_type} pipelineId={event.pipeline_id}
                timestamp={timestamp} ageLabel={formatShortAge(timestamp)} active={focused === event.event_id}
                onClick={() => onSelectFinding(event.event_id)} />}
            </li>;
          })}
        </ul> : <p className="px-4 pb-3 pg-body-sm pg-muted">No open findings in this group.</p>}
        {tier.events.length > 5 && <NavLink to="/app/findings" className="block px-4 py-2 pg-body-sm text-[var(--pg-primary)]">View all findings</NavLink>}
      </section>
    ))}
  </Panel>;
}
