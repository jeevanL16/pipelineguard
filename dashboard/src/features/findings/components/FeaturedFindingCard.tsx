import React from "react";
import { Badge, Button, EvidenceCodePanel, MonoChip } from "../../../ui";
import { getSeverityMeta } from "../../../rules/severity";
import type { ApiSecurityEvent } from "../../../services/api";
import {
  extractOffendingEvidence,
  formatOpenDurationPhrase,
  inferRuleForEvent,
  splitFindingDescription,
} from "../utils";

/**
 * Shared Gatehouse featured-item card with 4px severity left edge, real inline
 * offending-line panel (omitted when absent), single primary "Open evidence" action,
 * and optional "Mark resolved" secondary button.
 */
export function FeaturedFindingCard({
  finding,
  focused = false,
  resolving = false,
  heading: Heading = "h3",
  hintText = "J and K move, Enter opens",
  onOpenEvidence,
  onMarkResolved,
  className = "",
}: {
  finding: ApiSecurityEvent;
  focused?: boolean;
  resolving?: boolean;
  heading?: "h2" | "h3";
  hintText?: string | null;
  onOpenEvidence: (eventId: string) => void;
  onMarkResolved?: (finding: ApiSecurityEvent) => void;
  className?: string;
}) {
  const rule = inferRuleForEvent(finding);
  const meta = getSeverityMeta(finding.severity);
  const split = splitFindingDescription(finding);
  const structuredEvidence = extractOffendingEvidence(finding);

  return (
    <div
      data-featured-row="true"
      data-active={focused || undefined}
      className={`rounded-[10px] overflow-hidden relative flex transition-shadow ${
        focused ? "ring-2 ring-[var(--pg-primary)]" : ""
      } ${className}`}
      style={{ backgroundColor: meta.tintVar }}
    >
      <div
        aria-hidden="true"
        className="w-[4px] shrink-0"
        style={{ backgroundColor: meta.fgVar }}
      />

      <div className="flex-1 min-w-0 p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <Badge severity={finding.severity} className="bg-[var(--pg-panel)]" />
            {finding.is_demo && (
              <span className="px-2 py-0.5 rounded-[4px] border border-[var(--pg-line-strong)] bg-[var(--pg-panel)] pg-label-sm text-[var(--pg-text-muted)]">
                Demo
              </span>
            )}
            <span className="pg-code-sm text-[13px] font-medium text-[var(--pg-text-muted)]">
              {rule?.id ?? finding.event_id}
            </span>
          </div>
          <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum">
            {formatOpenDurationPhrase(finding.timestamp || finding.created_at)}
          </span>
        </div>

        <Heading className="text-[17px] sm:text-[18px] leading-[1.35] font-semibold text-[var(--pg-text)] m-0">
          {split.headline}
        </Heading>

        <div className="flex flex-wrap items-center gap-2">
          <MonoChip>{finding.pipeline_id || "global"}</MonoChip>
          {finding.file_path && (
            <span className="pg-code-sm text-[var(--pg-text-muted)]">
              {finding.file_path}
              {finding.line_number != null ? `:${finding.line_number}` : ""}
            </span>
          )}
          {structuredEvidence?.fromDescription && (
            <span className="px-1.5 py-0.5 rounded-[4px] border border-[var(--pg-line)] bg-[var(--pg-panel)] text-[12px] text-[var(--pg-text-muted)]">
              extracted from description
            </span>
          )}
        </div>

        {split.snippet && (
          <EvidenceCodePanel snippet={split.snippet} severity={finding.severity} />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="primary"
              size="compact"
              onClick={() => onOpenEvidence(finding.event_id)}
            >
              Open evidence
            </Button>
            {onMarkResolved && (
              <Button
                variant="secondary"
                size="compact"
                pending={resolving}
                pendingText="Resolving…"
                onClick={() => onMarkResolved(finding)}
              >
                Mark resolved
              </Button>
            )}
          </div>

          {hintText && (
            <span className="hidden sm:inline text-[12px] text-[var(--pg-text-muted)]">
              {hintText}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
