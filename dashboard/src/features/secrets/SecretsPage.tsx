import React, { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { SECRET_PATTERN_RULES } from "../../rules/sampleWorkflows";
import { getSeverityMeta } from "../../rules/severity";
import { Badge, ErrorPanel, MonoChip, Panel } from "../../ui";
import { ApiError, type ApiSecurityEvent } from "../../services/api";
import {
  useAuditLogsQuery,
  useFindingsQuery,
  useUpdateFindingStatusMutation,
} from "../findings/queries";
import { FindingsTable } from "../findings/components/FindingsTable";
import { FindingDrawer } from "../findings/components/FindingDrawer";

export function isSecretSecurityEvent(evt: ApiSecurityEvent): boolean {
  const src = (evt.source || "").toLowerCase();
  if (src === "secret" || src === "secrets") return true;
  if (/^PG-SEC-/i.test(evt.event_type || "")) return true;
  return /secret|access.?key|pat|token|credential|private.?key/i.test(
    `${evt.event_type} ${evt.description}`
  );
}

export function SecretsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const eventsQuery = useFindingsQuery();
  const auditQuery = useAuditLogsQuery();
  const statusMutation = useUpdateFindingStatusMutation();

  const drawerId = searchParams.get("finding");
  const events = eventsQuery.data ?? [];

  const secretFindings = useMemo(
    () => events.filter(isSecretSecurityEvent),
    [events]
  );

  const activeFinding = drawerId
    ? events.find((e) => e.event_id === drawerId) ?? null
    : null;

  const openDrawer = (eventId: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("finding", eventId);
    setSearchParams(next, { replace: false });
  };

  const closeDrawer = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("finding");
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="max-w-[1160px] space-y-6">
      <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 max-w-[42rem]">
        Secret scanning policy defined in{" "}
        <span className="pg-code-sm text-[var(--pg-text)]">security/secrets/severity.py</span>.
        Matched secrets are masked before leaving the runner.
      </p>

      {eventsQuery.isError && (
        <ErrorPanel
          message={
            eventsQuery.error instanceof Error
              ? eventsQuery.error.message
              : "Failed to load secret findings."
          }
          requestId={eventsQuery.error instanceof ApiError ? eventsQuery.error.requestId : null}
          onRetry={() => eventsQuery.refetch()}
        />
      )}

      <div className="space-y-3">
        <div className="flex items-baseline justify-between gap-4">
          <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
            Secret findings
          </h2>
          <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum">
            {secretFindings.length} recorded
          </span>
        </div>

        <FindingsTable
          events={secretFindings}
          loading={eventsQuery.isLoading}
          selectedFindingId={drawerId}
          onSelectFinding={openDrawer}
          onStatusChange={async (eventId, nextStatus, prev) => {
            await statusMutation.mutateAsync({
              eventId,
              status: nextStatus,
              previousStatus: prev,
            });
          }}
        />
      </div>

      <Panel padding="none" className="overflow-hidden">
        <div className="px-5 py-4 border-b border-[var(--pg-line)] flex items-baseline justify-between gap-4">
          <div>
            <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
              Active secret severity policy
            </h2>
            <p className="text-[13px] text-[var(--pg-text-muted)] m-0 mt-0.5">
              Every secret finding enforces BLOCK gate behavior and masks raw token bytes.
            </p>
          </div>
          <span className="text-[13px] font-medium text-[var(--pg-text-muted)] pg-tnum shrink-0">
            {SECRET_PATTERN_RULES.length} detectors
          </span>
        </div>

        {/* Mobile policy rows (< 768px) */}
        <ul className="md:hidden m-0 p-0 list-none divide-y divide-[var(--pg-line)]">
          {SECRET_PATTERN_RULES.map((rule) => {
            const meta = getSeverityMeta(rule.severity);
            return (
              <li key={rule.id} className="p-4 flex items-start gap-3">
                <span
                  aria-hidden="true"
                  className="w-[3px] self-stretch min-h-[44px] rounded-[1.5px] shrink-0"
                  style={{ backgroundColor: meta.fgVar }}
                />
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[15px] font-semibold text-[var(--pg-text)]">
                      {rule.name}
                    </span>
                    <Badge severity={rule.severity} />
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <MonoChip>{rule.id}</MonoChip>
                    <span
                      title={rule.pattern}
                      className="text-[12px] pg-mono text-[var(--pg-text-muted)] truncate max-w-full"
                    >
                      {rule.pattern}
                    </span>
                  </div>
                  <p className="text-[13px] text-[var(--pg-text-muted)] m-0">
                    {rule.description}
                  </p>
                </div>
              </li>
            );
          })}
        </ul>

        {/* Desktop policy table (>= 768px) */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead className="border-b border-[var(--pg-line)] bg-[var(--pg-panel)]">
              <tr>
                <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Detector</th>
                <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Severity</th>
                <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Pattern</th>
                <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Policy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--pg-line)]">
              {SECRET_PATTERN_RULES.map((rule) => {
                const meta = getSeverityMeta(rule.severity);
                return (
                  <tr key={rule.id} className="hover:bg-[var(--pg-raised)]/50 transition-colors">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-3">
                        <span
                          aria-hidden="true"
                          className="w-[3px] h-10 rounded-[1.5px] shrink-0"
                          style={{ backgroundColor: meta.fgVar }}
                        />
                        <div className="space-y-1">
                          <div className="text-[15px] font-semibold text-[var(--pg-text)]">
                            {rule.name}
                          </div>
                          <MonoChip>{rule.id}</MonoChip>
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <Badge severity={rule.severity} />
                    </td>
                    <td className="py-3 px-4">
                      <span
                        title={rule.pattern}
                        className="text-[12px] pg-mono text-[var(--pg-text-muted)] break-all"
                      >
                        {rule.pattern}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-[13px] text-[var(--pg-text-muted)]">
                      {rule.description}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>

      <FindingDrawer
        finding={activeFinding}
        auditLogs={auditQuery.data ?? []}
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
