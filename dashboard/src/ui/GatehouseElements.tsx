import React from "react";
import { Badge, SeverityShapeIcon } from "./Badge";
import { CI_GATE_THRESHOLD } from "../rules/analyzer";
import { getSeverityMeta } from "../rules/severity";
import type { ApiAuditLog } from "../services/api";
import {
  formatAuditTransitionSummary,
  formatIsoDateTime,
  formatRelativeTimeAgo,
  getAgeFillFraction,
  type OffendingLine,
  type PipelineRiskSummary,
} from "../features/findings/utils";

/**
 * 1px-outlined JetBrains Mono chip (>= 12px) for pipeline, rule, run, and digest IDs.
 */
export function MonoChip({
  children,
  title,
  className = "",
}: {
  children: React.ReactNode;
  title?: string;
  className?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center px-2 h-6 rounded-[5px] border border-[var(--pg-line)] bg-[var(--pg-panel)] text-[var(--pg-text)] pg-code-sm text-[12px] pg-tnum max-w-full truncate ${className}`}
    >
      {children}
    </span>
  );
}

/**
 * Compact 60x4px severity-coloured age bar paired with right-aligned tabular age text.
 */
export function AgeBar({
  ageLabel,
  timestamp,
  severity,
  className = "",
}: {
  ageLabel: string;
  timestamp?: string | null;
  severity: string;
  className?: string;
}) {
  const meta = getSeverityMeta(severity);
  const fillFraction = getAgeFillFraction(timestamp);
  const fillPx = Math.max(5, Math.round(60 * fillFraction));

  return (
    <div className={`flex flex-col items-end gap-1.5 shrink-0 ${className}`}>
      <span className="pg-data-md text-[var(--pg-text)] pg-tnum leading-none">
        {ageLabel}
      </span>
      <div
        aria-hidden="true"
        className="w-[60px] h-[4px] rounded-[2px] bg-[var(--pg-raised)] overflow-hidden"
      >
        <div
          className="h-full rounded-[2px]"
          style={{
            width: `${fillPx}px`,
            backgroundColor: meta.fgVar,
          }}
        />
      </div>
    </div>
  );
}

/**
 * Dark inline evidence line snippet with 3px left severity accent bar.
 */
export function EvidenceCodePanel({
  snippet,
  severity,
  className = "",
}: {
  snippet: OffendingLine | null;
  severity: string;
  className?: string;
}) {
  if (!snippet?.lineText) return null;
  const meta = getSeverityMeta(severity);

  return (
    <div
      className={`pg-force-dark rounded-[var(--pg-radius-sm)] border border-[var(--pg-line)] bg-[var(--pg-canvas)] text-[var(--pg-text)] overflow-x-auto flex items-stretch ${className}`}
    >
      <div
        aria-hidden="true"
        className="w-[3px] shrink-0"
        style={{ backgroundColor: meta.fgVar }}
      />
      <div className="px-3.5 py-2.5 flex items-center gap-3 pg-code-sm text-[13px] min-w-0">
        {snippet.lineNumber !== undefined && (
          <span className="text-[var(--pg-text-muted)] pg-tnum select-none shrink-0">
            {snippet.lineNumber}
          </span>
        )}
        <code className="text-[var(--pg-text)] whitespace-nowrap">{snippet.lineText}</code>
      </div>
    </div>
  );
}

/**
 * Two-line queue row with 3px left severity edge, 15px headline, mono rule/pipeline line, and AgeBar.
 */
export function SeverityEdgeRow({
  severity,
  title,
  ruleOrEventId,
  pipelineId,
  ageLabel,
  timestamp,
  active = false,
  badgeExtra,
  onClick,
}: {
  severity: string;
  title: string;
  ruleOrEventId: string;
  pipelineId?: string | null;
  ageLabel: string;
  timestamp?: string | null;
  active?: boolean;
  badgeExtra?: React.ReactNode;
  onClick?: () => void;
}) {
  const meta = getSeverityMeta(severity);

  return (
    <button
      type="button"
      onClick={onClick}
      data-active={active || undefined}
      className={`w-full text-left flex items-center justify-between gap-4 px-5 py-3 min-h-[68px] transition-colors duration-120 cursor-pointer ${
        active ? "bg-[var(--pg-raised)]/65" : "bg-transparent hover:bg-[var(--pg-raised)]/50"
      }`}
    >
      <div className="flex items-center gap-3.5 min-w-0 flex-1">
        <span
          aria-hidden="true"
          className="w-[3px] h-11 rounded-[1.5px] shrink-0"
          style={{ backgroundColor: meta.fgVar }}
        />
        <Badge severity={severity} className="shrink-0" />
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex items-center gap-2 min-w-0">
            <span
              title={title}
              className="text-[15px] leading-[1.35] font-semibold text-[var(--pg-text)] truncate block"
            >
              {title}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[12px] leading-tight text-[var(--pg-text-muted)] pg-mono pg-tnum">
            <span className="shrink-0">{ruleOrEventId}</span>
            <span className="truncate">{pipelineId || "global"}</span>
            {badgeExtra}
          </div>
        </div>
      </div>

      <AgeBar ageLabel={ageLabel} timestamp={timestamp} severity={severity} />
    </button>
  );
}

/**
 * Per-pipeline bullet bar list plotted against CI_GATE_THRESHOLD.
 */
export function PipelineRiskList({
  rows,
  threshold = CI_GATE_THRESHOLD,
}: {
  rows: readonly PipelineRiskSummary[];
  threshold?: number;
}) {
  if (rows.length === 0) return null;

  return (
    <div className="relative pt-5">
      {/* Vertical dashed gate marker spanning across the bullet tracks */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-0 bottom-1 -translate-x-1/2 flex flex-col items-center z-10"
        style={{ left: `${threshold}%` }}
      >
        <span className="text-[12px] font-medium text-[var(--pg-text-muted)] pg-tnum bg-[var(--pg-panel)] px-1 leading-none">
          Gate {threshold}
        </span>
        <span className="w-px flex-1 border-l border-dashed border-[var(--pg-line-strong)] mt-1" />
      </div>

      <ul className="m-0 p-0 list-none space-y-3.5">
        {rows.map((row) => {
          const isClean = row.openCount === 0;
          const meta = isClean ? getSeverityMeta("PASS") : getSeverityMeta(row.worstSeverity);
          const pct = isClean ? 0 : Math.min(100, Math.max(2, row.maxScore));

          return (
            <li key={row.pipelineId} className="space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-[12px]">
                <span
                  title={row.pipelineId}
                  className="pg-mono text-[var(--pg-text)] truncate min-w-0"
                >
                  {row.pipelineId}
                </span>

                {isClean ? (
                  <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[var(--pg-text-muted)] shrink-0">
                    <span style={{ color: "var(--pg-pass)" }}>
                      <SeverityShapeIcon shape="check" />
                    </span>
                    <span>None open</span>
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 shrink-0">
                    <span style={{ color: meta.fgVar }}>
                      <SeverityShapeIcon shape={meta.shape} />
                    </span>
                    <span className="text-[14px] font-semibold text-[var(--pg-text)] pg-tnum">
                      {row.maxScore}
                    </span>
                  </span>
                )}
              </div>

              <div className="relative h-2 w-full rounded-[var(--pg-radius-sm)] bg-[var(--pg-raised)] overflow-hidden">
                {pct > 0 && (
                  <div
                    className="h-full rounded-[var(--pg-radius-sm)] transition-[width] duration-200"
                    style={{
                      width: `${pct}%`,
                      backgroundColor: meta.fgVar,
                    }}
                  />
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/**
 * Record-style list of triage decisions (icon, transition text, optional actor, relative time).
 */
export function DecisionList({
  entries,
  showActor = false,
  onSelectEvent,
}: {
  entries: readonly ApiAuditLog[];
  showActor?: boolean;
  onSelectEvent?: (eventId: string) => void;
}) {
  if (entries.length === 0) return null;

  return (
    <ul className="m-0 p-0 list-none divide-y divide-[var(--pg-line)]">
      {entries.map((entry) => {
        const summary = formatAuditTransitionSummary(entry);
        const rel = formatRelativeTimeAgo(entry.changed_at);
        const iso = formatIsoDateTime(entry.changed_at);

        return (
          <li
            key={entry.id}
            className="py-2.5 flex items-center justify-between gap-3 text-[13px]"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="shrink-0" style={{ color: "var(--pg-pass)" }}>
                <SeverityShapeIcon shape="check" />
              </span>
              {onSelectEvent ? (
                <button
                  type="button"
                  onClick={() => onSelectEvent(entry.event_id)}
                  title={summary}
                  className="text-left text-[var(--pg-text)] hover:underline truncate cursor-pointer bg-transparent p-0 border-0 font-normal text-[13px]"
                >
                  {summary}
                </button>
              ) : (
                <span title={summary} className="text-[var(--pg-text)] truncate">
                  {summary}
                </span>
              )}
              {showActor && (
                <MonoChip className="hidden sm:inline-flex">{entry.actor}</MonoChip>
              )}
            </div>

            <span
              title={iso}
              className="text-[12px] text-[var(--pg-text-muted)] pg-tnum shrink-0"
            >
              {rel}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
