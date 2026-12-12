import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createPipeline,
  deletePipeline,
  getPipelines,
  getRuns,
  getScanConfigStatus,
  triggerPipelineScan,
  triggerScanAllPipelines,
  type ApiPipeline,
} from "../../services/api";

export function usePipelinesQuery() {
  return useQuery({
    queryKey: ["pipelines"],
    queryFn: getPipelines,
    refetchInterval: (query) => {
      const list = query.state.data;
      if (!list) return false;
      return list.some(
        (p) => p.last_scan_status === "queued" || p.last_scan_status === "running"
      )
        ? 2000
        : false;
    },
  });
}

export function useRunsQuery(pipelineId?: string | null) {
  return useQuery({
    queryKey: ["runs", pipelineId || "all"],
    queryFn: () => getRuns(pipelineId),
  });
}

export function useCreatePipelineMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: createPipeline,
    onSuccess: (created) => {
      queryClient.setQueryData<ApiPipeline[]>(["pipelines"], (prev) =>
        prev ? [created, ...prev.filter((p) => p.pipeline_id !== created.pipeline_id)] : [created]
      );
      queryClient.invalidateQueries({ queryKey: ["pipelines"] });
      queryClient.invalidateQueries({ queryKey: ["events"] });
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["auditLogs"] });
    },
  });
}

export function useScanPipelineMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (pipelineId: string) => triggerPipelineScan(pipelineId),
    onSuccess: (updated) => {
      queryClient.setQueryData<ApiPipeline[]>(["pipelines"], (prev) =>
        prev ? prev.map((p) => (p.pipeline_id === updated.pipeline_id ? updated : p)) : [updated]
      );
      queryClient.invalidateQueries({ queryKey: ["pipelines"] });
      queryClient.invalidateQueries({ queryKey: ["scanConfig"] });
      queryClient.invalidateQueries({ queryKey: ["events"] });
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["auditLogs"] });
    },
  });
}

export function useScanConfigQuery() {
  return useQuery({
    queryKey: ["scanConfig"],
    queryFn: getScanConfigStatus,
  });
}

export function useScanAllPipelinesMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: triggerScanAllPipelines,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pipelines"] });
      queryClient.invalidateQueries({ queryKey: ["scanConfig"] });
      queryClient.invalidateQueries({ queryKey: ["events"] });
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["auditLogs"] });
    },
  });
}

export function useDeletePipelineMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (pipelineId: string) => deletePipeline(pipelineId),
    onSuccess: (_res, pipelineId) => {
      queryClient.setQueryData<ApiPipeline[]>(["pipelines"], (prev) =>
        prev ? prev.filter((p) => p.pipeline_id !== pipelineId) : []
      );
      queryClient.invalidateQueries({ queryKey: ["pipelines"] });
      queryClient.invalidateQueries({ queryKey: ["events"] });
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["auditLogs"] });
    },
  });
}
