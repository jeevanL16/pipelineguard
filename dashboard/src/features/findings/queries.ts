import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getAuditLogs,
  getSecurityEvents,
  updateSecurityEventStatus,
  type ApiSecurityEvent,
} from "../../services/api";
import { SEVERITY_META } from "../../rules/severity";
import type { FindingStatus } from "../../rules/schemas";

export function useFindingsQuery(pipelineId?: string | null) {
  return useQuery({
    queryKey: ["events", pipelineId || "all"],
    queryFn: () => getSecurityEvents(pipelineId),
  });
}

export function useAuditLogsQuery(pipelineId?: string | null) {
  return useQuery({
    queryKey: ["auditLogs", pipelineId || "all"],
    queryFn: () => getAuditLogs(pipelineId),
  });
}

export function useUpdateFindingStatusMutation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      eventId,
      status,
    }: {
      eventId: string;
      status: FindingStatus;
      previousStatus?: string;
    }) => {
      return updateSecurityEventStatus(eventId, status);
    },
    onMutate: async ({ eventId, status }) => {
      await queryClient.cancelQueries({ queryKey: ["events"] });
      const snapshots = queryClient.getQueriesData<ApiSecurityEvent[]>({ queryKey: ["events"] });
      for (const [key, data] of snapshots) {
        if (!data) continue;
        queryClient.setQueryData<ApiSecurityEvent[]>(
          key,
          data.map((evt) => (evt.event_id === eventId ? { ...evt, status } : evt))
        );
      }
      return { snapshots };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.snapshots) {
        for (const [key, data] of ctx.snapshots) {
          queryClient.setQueryData(key, data);
        }
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["events"] });
      queryClient.invalidateQueries({ queryKey: ["auditLogs"] });
    },
  });
}

/**
 * Ranks open/investigating findings strictly by severity first, then age (oldest first),
 * so the ordering can always be explained in one sentence.
 */
export function rankNeedsAttention(events: readonly ApiSecurityEvent[]): ApiSecurityEvent[] {
  return [...events]
    .filter((e) => e.status === "OPEN" || e.status === "INVESTIGATING")
    .sort((a, b) => {
      const sa = SEVERITY_META[(a.severity || "INFO").toUpperCase() as keyof typeof SEVERITY_META]?.order ?? 99;
      const sb = SEVERITY_META[(b.severity || "INFO").toUpperCase() as keyof typeof SEVERITY_META]?.order ?? 99;
      if (sa !== sb) return sa - sb;
      const ta = Date.parse(a.timestamp || a.created_at || "") || 0;
      const tb = Date.parse(b.timestamp || b.created_at || "") || 0;
      return ta - tb; // Oldest first
    });
}
