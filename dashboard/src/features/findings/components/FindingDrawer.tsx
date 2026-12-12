import React from "react";
import { Badge, CodePanel, Drawer, LocalTime, Select, useToast } from "../../../ui";
import { CopyButton } from "../../../ui/CopyButton";
import { normalizeSeverity, STATUS_LABELS, STATUS_VERBS } from "../../../rules/severity";
import type { FindingStatus } from "../../../rules/schemas";
import type { ApiAuditLog, ApiSecurityEvent } from "../../../services/api";
import {
  buildEvidenceYamlForEvent,
  inferRuleForEvent,
  suggestFindingDiff,
} from "../utils";

const STATUS_OPTIONS: readonly { value: FindingStatus; label: string }[] = [
  { value: "OPEN", label: STATUS_LABELS.OPEN },
  { value: "INVESTIGATING", label: STATUS_LABELS.INVESTIGATING },
  { value: "RESOLVED", label: STATUS_LABELS.RESOLVED },
  { value: "FALSE_POSITIVE", label: STATUS_LABELS.FALSE_POSITIVE },
];

export function FindingDrawer({
  finding,
  auditLogs,
  onClose,
  onStatusChange,
  pending,
}: {
  finding: ApiSecurityEvent | null;
  auditLogs: readonly ApiAuditLog[];
  onClose: () => void;
  onStatusChange: (eventId: string, nextStatus: FindingStatus, prevStatus: string) => Promise<void>;
  pending?: boolean;
}) {
  const { pushToast } = useToast();

  if (!finding) {
    return (
      <Drawer open={false} onOpenChange={() => onClose()} title="">
        {null}
      </Drawer>
    );
  }

  const rule = inferRuleForEvent(finding);
  const severity = normalizeSeverity(finding.severity);
  const evidence = buildEvidenceYamlForEvent(finding);
  const suggestion = suggestFindingDiff(rule?.id, finding.code_snippet?.trim());
  const relatedLogs = auditLogs.filter((l) => l.event_id === finding.event_id);

  const handleChange = async (next: string) => {
    const prev = finding.status || "OPEN";
    const nextStatus = next as FindingStatus;
    if (nextStatus === prev) return;
    try {
      await onStatusChange(finding.event_id, nextStatus, prev);
      pushToast({
        message: `${finding.event_id} ${STATUS_VERBS[nextStatus]}.`,
        tone: nextStatus === "RESOLVED" ? "pass" : "neutral",
        durationMs: 6000,
        actionLabel: "Undo",
        onAction: async () => {
          await onStatusChange(finding.event_id, prev as FindingStatus, nextStatus);
        },
      });
    } catch (err) {
      pushToast({
        message: err instanceof Error ? err.message : "Failed to update finding status.",
        tone: "critical",
      });
    }
  };

  return (
    <Drawer
      open={Boolean(finding)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={rule ? rule.title : finding.event_type}
      subtitle={`${finding.event_id}${rule ? ` · ${rule.id} (${rule.cwe})` : ""}`}
    >
      <div className="space-y-6">
        {/* Summary & Status Control */}
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-[var(--pg-line)]">
          <div className="flex flex-wrap items-center gap-3">
            <Badge severity={severity} />
            {finding.is_demo && (
              <span className="px-2 py-0.5 rounded-[4px] border border-[var(--pg-line-strong)] bg-[var(--pg-raised)] pg-label-sm text-[var(--pg-text-muted)]">
                Demo
              </span>
            )}
            <span className="pg-code-sm pg-tnum text-[var(--pg-text)]">
              Risk {finding.risk_score}/100
            </span>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="drawer-status-select" className="pg-label-sm text-[var(--pg-text-muted)]">
              Status
            </label>
            <Select
              id="drawer-status-select"
              size="compact"
              disabled={pending}
              value={finding.status || "OPEN"}
              options={STATUS_OPTIONS}
              onValueChange={handleChange}
            />
          </div>
        </div>

        {/* Description & Metadata */}
        <div className="space-y-2">
          <h3 className="pg-label-md text-[var(--pg-text)] m-0">What was detected</h3>
          <p className="pg-body-sm text-[var(--pg-text)] m-0">{finding.description}</p>
          <dl className="grid grid-cols-2 gap-3 pt-2 pg-body-sm">
            <div>
              <dt className="text-[var(--pg-text-muted)]">Pipeline</dt>
              <dd className="pg-code-sm text-[var(--pg-text)] m-0">
                {finding.pipeline_id || "global"}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--pg-text-muted)]">Source</dt>
              <dd className="pg-code-sm text-[var(--pg-text)] m-0">{finding.source}</dd>
            </div>
            {(finding.file_path || finding.commit_sha) && (
              <>
                <div>
                  <dt className="text-[var(--pg-text-muted)]">Location</dt>
                  <dd className="pg-code-sm text-[var(--pg-text)] m-0 break-all">
                    {finding.file_path || "—"}
                    {finding.line_number != null ? `:${finding.line_number}` : ""}
                  </dd>
                </div>
                <div>
                  <dt className="text-[var(--pg-text-muted)]">Commit SHA</dt>
                  <dd className="pg-code-sm text-[var(--pg-text)] m-0 flex flex-wrap items-center gap-1">
                    {finding.commit_sha ? <>
                      <code title={finding.commit_sha}>{finding.commit_sha.slice(0, 12)}</code>
                      <CopyButton value={finding.commit_sha} label="Copy commit SHA" />
                    </> : "—"}
                  </dd>
                </div>
              </>
            )}
          </dl>
        </div>

        {/* Repository code evidence */}
        {evidence ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="pg-label-md text-[var(--pg-text)] m-0">Repository evidence</h3>
              <span className="px-2 py-0.5 rounded-[4px] border border-[var(--pg-line)] bg-[var(--pg-raised)] text-[12px] font-medium text-[var(--pg-text-muted)]">
                {evidence.fromDescription
                  ? "extracted from description"
                  : `${evidence.filePath || "workflow"}${evidence.lineNumber != null ? `:${evidence.lineNumber}` : ""}`}
              </span>
            </div>
            <CodePanel
              title={
                evidence.fromDescription
                  ? `${finding.source} · extracted from description`
                  : `${evidence.filePath || finding.source}${evidence.lineNumber != null ? `:${evidence.lineNumber}` : ""}`
              }
              code={evidence.code}
              wrap
              lineAnnotations={{
                [evidence.flaggedLine]: { severity },
              }}
            />
          </div>
        ) : (
          <div className="space-y-1.5">
            <h3 className="pg-label-md text-[var(--pg-text)] m-0">Repository evidence</h3>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
              This finding has no stored snippet. Use the location above to inspect the scanned file when it is available.
            </p>
          </div>
        )}

        {/* Separated static Rule Guidance — never blended as repo code */}
        <div className="space-y-2.5 pt-3 border-t border-[var(--pg-line)]">
          <h3 className="pg-label-md text-[var(--pg-text)] m-0">
            Rule guidance (not your code)
          </h3>
          {rule ? (
            <div className="space-y-2">
              <p className="pg-body-sm text-[var(--pg-text)] m-0">{rule.description}</p>
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">{rule.remediation}</p>
              <div className="rounded-[6px] border border-[var(--pg-line)] bg-[var(--pg-raised)] px-3 py-2 pg-code-sm text-[var(--pg-text)]">
                Pattern example: {rule.fixSummary}
              </div>
            </div>
          ) : (
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
              Verify the flagged configuration and rotate any exposed credentials immediately.
            </p>
          )}
        </div>

        <section className="space-y-2 pt-3 border-t border-[var(--pg-line)]" aria-label="Fix">
          <h3 className="pg-label-md">Fix</h3>
          {suggestion ? <>
            <p className="pg-body-sm pg-muted">{rule?.id === "PG-WF-019"
              ? "Replace the placeholder with the reviewed action commit before applying this template."
              : "Confirm which scopes the job needs before applying this suggestion."}</p>
            <CodePanel title="Suggested diff" code={suggestion} wrap lineAnnotations={Object.fromEntries(
              suggestion.split("\n").map((line, index) => [index + 1, { diff: line.startsWith("-") ? "removed" : "added" }]),
            )} />
          </> : <p className="pg-body-sm pg-muted">Use the rule guidance to prepare a change in your repository, then rescan.</p>}
        </section>

        {/* Status History */}
        <div className="space-y-2.5 pt-2 border-t border-[var(--pg-line)]">
          <h3 className="pg-label-md text-[var(--pg-text)] m-0">History</h3>
          {relatedLogs.length === 0 ? (
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
              No status transitions recorded for this finding yet.
            </p>
          ) : (
            <ul className="m-0 p-0 list-none space-y-2">
              {relatedLogs.map((log) => (
                <li
                  key={log.id}
                  className="flex items-center justify-between gap-3 py-1.5 border-b border-[var(--pg-line)] last:border-b-0 pg-body-sm"
                >
                  <div className="space-y-0.5">
                    <span className="pg-code-sm text-[var(--pg-text)]">
                      {log.previous_status || "OPEN"} → {log.new_status}
                    </span>
                    {log.reason && (
                      <div className="text-[12px] text-[var(--pg-text-muted)]">
                        {log.reason}
                      </div>
                    )}
                  </div>
                  <span className="text-[var(--pg-text-muted)] pg-data-md">
                    {log.actor} · <LocalTime iso={log.changed_at} mode="datetime" />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Drawer>
  );
}
