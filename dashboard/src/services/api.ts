import { z } from "zod";

const OPERATOR_TOKEN_KEY = "pg-operator-api-token";

export function getOperatorToken(): string {
  try {
    return sessionStorage.getItem(OPERATOR_TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setOperatorToken(token: string): void {
  try {
    if (token) sessionStorage.setItem(OPERATOR_TOKEN_KEY, token);
    else sessionStorage.removeItem(OPERATOR_TOKEN_KEY);
  } catch {
    throw new Error("Browser session storage is unavailable.");
  }
}

export const ScanStatusSchema = z.enum(["never", "queued", "running", "done", "failed"]);
export type ScanStatus = z.infer<typeof ScanStatusSchema>;

export const ApiPipelineSchema = z.object({
  id: z.number(),
  pipeline_id: z.string(),
  name: z.string(),
  repository: z.string().nullable().optional(),
  branch: z.string().nullable().optional(),
  status: z.string(),
  is_demo: z.boolean().nullable().optional(),
  last_scan_at: z.string().nullable().optional(),
  last_scan_status: z.string().nullable().optional(),
  last_scan_ref: z.string().nullable().optional(),
  last_scan_error: z.string().nullable().optional(),
  last_scan_files: z.number().nullable().optional(),
  created_at: z.string().nullable().optional(),
});
export type ApiPipeline = z.infer<typeof ApiPipelineSchema>;

export const ApiPipelineRunSchema = z.object({
  id: z.number(),
  run_id: z.string(),
  pipeline_id: z.number(),
  branch: z.string().nullable().optional(),
  status: z.string(),
  risk_score: z.number().nullable().optional(),
  is_demo: z.boolean().nullable().optional(),
  started_at: z.string().nullable().optional(),
  completed_at: z.string().nullable().optional(),
  created_at: z.string(),
});
export type ApiPipelineRun = z.infer<typeof ApiPipelineRunSchema>;

export const ApiSecurityEventSchema = z.object({
  id: z.number(),
  event_id: z.string(),
  pipeline_id: z.string().nullable().optional(),
  source: z.string(),
  event_type: z.string(),
  severity: z.string(),
  risk_score: z.number(),
  status: z.string(),
  description: z.string(),
  file_path: z.string().nullable().optional(),
  line_number: z.number().nullable().optional(),
  code_snippet: z.string().nullable().optional(),
  fingerprint: z.string().nullable().optional(),
  commit_sha: z.string().nullable().optional(),
  is_demo: z.boolean().nullable().optional(),
  timestamp: z.string().nullable().optional(),
  created_at: z.string(),
});
export type ApiSecurityEvent = z.infer<typeof ApiSecurityEventSchema>;

export const ApiAuditLogSchema = z.object({
  id: z.number(),
  event_id: z.string(),
  previous_status: z.string().nullable().optional(),
  new_status: z.string(),
  actor: z.string(),
  reason: z.string().nullable().optional(),
  is_demo: z.boolean().nullable().optional(),
  changed_at: z.string().nullable().optional(),
});
export type ApiAuditLog = z.infer<typeof ApiAuditLogSchema>;

export class ApiError extends Error {
  status: number;
  requestId: string;

  constructor(message: string, status: number, requestId: string) {
    super(message);
    this.status = status;
    this.requestId = requestId;
  }
}

export interface TimedResponse<T> {
  data: T;
  status: number;
  durationMs: number;
  requestId: string;
  totalCount: number | null;
}

export async function apiRequestWithMeta<T>(
  path: string,
  options: RequestInit = {}
): Promise<TimedResponse<T>> {
  const headers = new Headers(options.headers || {});
  const operatorToken = getOperatorToken();
  if (operatorToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${operatorToken}`);
  }
  if (options.method && !["GET", "HEAD", "OPTIONS"].includes(options.method)) {
    headers.set("X-PipelineGuard-CSRF", "1");
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const started = performance.now();
  const response = await fetch(path, {
    ...options,
    headers,
    credentials: "same-origin",
  });
  const durationMs = Math.round(performance.now() - started);
  const resolvedRequestId = response.headers.get("x-request-id") || "";

  if (response.status === 401 && !path.startsWith("/api/auth/")) {
    throw new ApiError("An administrator operator API token is required for this action.", 401, resolvedRequestId);
  }

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const msg =
      (typeof data.detail === "string" ? data.detail : data.detail?.message) ||
      `Request failed with status ${response.status}`;
    throw new ApiError(msg, response.status, resolvedRequestId);
  }

  const data = (await response.json()) as T;
  const totalHeader = response.headers.get("x-total-count");
  const parsedTotal = totalHeader !== null && /^\d+$/.test(totalHeader) ? Number(totalHeader) : null;
  return {
    data,
    status: response.status,
    durationMs,
    requestId: resolvedRequestId,
    totalCount: parsedTotal,
  };
}

export async function getBackendHealth() {
  return apiRequestWithMeta<{ status: string; service: string }>("/api/health");
}

export async function testBackendConnection() {
  return apiRequestWithMeta<{ message: string; backend: string }>("/api/test");
}

export interface ApiActiveCapability {
  key: string;
  label: string;
  category: string;
  active: boolean;
}

export interface ApiAboutSettings {
  version: string;
  commit_sha: string;
  environment: string;
  database_backend: string;
  active_capabilities: ApiActiveCapability[];
}

export async function getSettingsAbout(): Promise<ApiAboutSettings> {
  const { data } = await apiRequestWithMeta<ApiAboutSettings>("/api/settings/about");
  return data;
}

const LIST_PAGE_LIMIT = 500;
const LIST_MAX_PAGES = 20;

async function fetchAllPages<T>(basePath: string, queryParams: Record<string, string | null | undefined> = {}): Promise<T[]> {
  const buildUrl = (offset: number) => {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(queryParams)) {
      if (v) params.set(k, v);
    }
    params.set("limit", String(LIST_PAGE_LIMIT));
    params.set("offset", String(offset));
    return `${basePath}?${params.toString()}`;
  };

  const first = await apiRequestWithMeta<T[]>(buildUrl(0));
  const combined = [...first.data];
  const expectedTotal = first.totalCount;
  if (expectedTotal === null || combined.length >= expectedTotal || first.data.length < LIST_PAGE_LIMIT) {
    return combined;
  }

  let offset = first.data.length;
  for (let page = 1; page < LIST_MAX_PAGES && combined.length < expectedTotal; page += 1) {
    const next = await apiRequestWithMeta<T[]>(buildUrl(offset));
    if (next.data.length === 0) break;
    combined.push(...next.data);
    offset += next.data.length;
  }
  return combined;
}

export async function getPipelines(): Promise<ApiPipeline[]> {
  const data = await fetchAllPages<ApiPipeline>("/api/pipelines");
  if (import.meta.env.DEV) {
    z.array(ApiPipelineSchema).parse(data);
  }
  return data;
}

export async function createPipeline(payload: {
  pipeline_id: string;
  name: string;
  repository?: string;
  branch?: string;
  status?: string;
}): Promise<ApiPipeline> {
  const { data } = await apiRequestWithMeta<ApiPipeline>("/api/pipelines", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data;
}

export async function getRuns(pipelineId?: string | null): Promise<ApiPipelineRun[]> {
  const data = await fetchAllPages<ApiPipelineRun>("/api/runs", { pipeline_id: pipelineId });
  if (import.meta.env.DEV) {
    z.array(ApiPipelineRunSchema).parse(data);
  }
  return data;
}

export async function getSecurityEvents(pipelineId?: string | null): Promise<ApiSecurityEvent[]> {
  const data = await fetchAllPages<ApiSecurityEvent>("/api/events", { pipeline_id: pipelineId });
  if (import.meta.env.DEV) {
    z.array(ApiSecurityEventSchema).parse(data);
  }
  return data;
}

export async function triggerPipelineScan(pipelineId: string): Promise<ApiPipeline> {
  const { data } = await apiRequestWithMeta<ApiPipeline>(
    `/api/pipelines/${encodeURIComponent(pipelineId)}/scan`,
    { method: "POST" }
  );
  return data;
}

export interface ApiScanConfigStatus {
  github_token_configured: boolean;
  token_env_var: string;
  unauthenticated_limit_per_hour: number;
  unscanned_count: number;
}

export interface ApiScanAllResponse {
  queued_count: number;
  skipped_count: number;
  queued_pipeline_ids: string[];
  github_token_configured: boolean;
  message: string;
}

export async function getScanConfigStatus(): Promise<ApiScanConfigStatus> {
  const { data } = await apiRequestWithMeta<ApiScanConfigStatus>("/api/pipelines/scan-config");
  return data;
}

export async function triggerScanAllPipelines(): Promise<ApiScanAllResponse> {
  const { data } = await apiRequestWithMeta<ApiScanAllResponse>("/api/pipelines/scan-all", {
    method: "POST",
  });
  return data;
}

export async function deletePipeline(pipelineId: string): Promise<{ deleted: string }> {
  const { data } = await apiRequestWithMeta<{ deleted: string }>(
    `/api/pipelines/${encodeURIComponent(pipelineId)}`,
    { method: "DELETE" }
  );
  return data;
}

export async function updateSecurityEventStatus(
  eventId: string,
  newStatus: string
): Promise<ApiSecurityEvent> {
  const { data } = await apiRequestWithMeta<ApiSecurityEvent>(
    `/api/events/${encodeURIComponent(eventId)}/status`,
    {
      method: "PATCH",
      body: JSON.stringify({ status: newStatus }),
    }
  );
  return data;
}

export async function getAuditLogs(pipelineId?: string | null): Promise<ApiAuditLog[]> {
  const data = await fetchAllPages<ApiAuditLog>("/api/audit-logs", { pipeline_id: pipelineId });
  if (import.meta.env.DEV) {
    z.array(ApiAuditLogSchema).parse(data);
  }
  return data;
}

export class RepositoryLookupError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export interface RepositoryResolution {
  owner: string;
  repo: string;
  suggestedId: string;
  defaultBranch: string;
  branches: string[];
  workflows: string[];
  source: "github-public" | "github-proxy";
  notFoundOrEmpty?: boolean;
}

export function parseGitHubOwnerRepo(rawUrl: string): { owner: string; repo: string } | null {
  try {
    const u = new URL(rawUrl.trim());
    if (u.protocol !== "https:" || u.hostname !== "github.com" || u.port || u.username || u.password || u.search || u.hash) return null;
    const parts = u.pathname.replace(/\.git$/i, "").split("/").filter(Boolean);
    if (parts.length !== 2 || !/^[a-z\d-]+$/i.test(parts[0]) || !/^[a-z\d_.-]+$/i.test(parts[1])) return null;
    return { owner: parts[0], repo: parts[1] };
  } catch {
    return null;
  }
}

export function suggestPipelineId(repoName: string): string {
  const clean = repoName
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40);
  const candidate = clean.startsWith("pipe-") ? clean : `pipe-${clean || "repo"}`;
  return candidate.slice(0, 48);
}

/** Resolve GitHub metadata directly or via backend proxy; surfaces 403/404/429/timeout explicitly. */
export async function resolveRepositoryUrl(
  rawUrl: string,
  options?: { useBackendProxy?: boolean }
): Promise<RepositoryResolution> {
  const parsed = parseGitHubOwnerRepo(rawUrl);
  if (!parsed) {
    throw new RepositoryLookupError("Enter a valid https://github.com/owner/repo URL.", 400);
  }
  const suggestedId = suggestPipelineId(parsed.repo);
  const useProxy =
    options?.useBackendProxy ??
    import.meta.env?.VITE_USE_BACKEND_GITHUB_PROXY === "true";

  if (useProxy) {
    let proxyRes: Response;
    try {
      const headers = new Headers({ Accept: "application/json" });
      const operatorToken = getOperatorToken();
      if (operatorToken) headers.set("Authorization", `Bearer ${operatorToken}`);
      proxyRes = await fetch(
        `/api/integrations/github/repository?owner=${encodeURIComponent(parsed.owner)}&repo=${encodeURIComponent(parsed.repo)}`,
        {
          headers,
          credentials: "same-origin",
        }
      );
    } catch {
      throw new RepositoryLookupError("Unable to reach the backend GitHub proxy endpoint.", 502);
    }
    if (!proxyRes.ok) {
      const errBody = (await proxyRes.json().catch(() => ({}))) as { detail?: unknown };
      const detail = typeof errBody.detail === "string" ? errBody.detail : null;
      if (proxyRes.status === 429) {
        throw new RepositoryLookupError(detail || "GitHub proxy rate limit exceeded (HTTP 429).", 429);
      }
      if (proxyRes.status === 403) {
        throw new RepositoryLookupError(detail || "GitHub repository access forbidden or rate-limited (HTTP 403).", 403);
      }
      if (proxyRes.status === 404) {
        throw new RepositoryLookupError(detail || "GitHub repository not found (HTTP 404).", 404);
      }
      if (proxyRes.status === 504) {
        throw new RepositoryLookupError(detail || "Upstream GitHub lookup timed out (HTTP 504).", 504);
      }
      throw new RepositoryLookupError(detail || `GitHub proxy failed with status ${proxyRes.status}.`, proxyRes.status);
    }
    return (await proxyRes.json()) as RepositoryResolution;
  }

  let repoRes: Response;
  try {
    repoRes = await fetch(
      `https://api.github.com/repos/${encodeURIComponent(parsed.owner)}/${encodeURIComponent(parsed.repo)}`,
      { headers: { Accept: "application/vnd.github+json" } }
    );
  } catch (err) {
    const isTimeout = err instanceof Error && err.name === "TimeoutError";
    throw new RepositoryLookupError(
      isTimeout
        ? "GitHub API request timed out while inspecting repository."
        : "Network failure while contacting GitHub API.",
      isTimeout ? 504 : 502
    );
  }

  if (repoRes.status === 429) {
    throw new RepositoryLookupError("GitHub API rate limit exceeded (HTTP 429). Retry shortly or use backend GITHUB_TOKEN.", 429);
  }
  if (repoRes.status === 403) {
    throw new RepositoryLookupError("GitHub access denied or rate-limited (HTTP 403). Private repositories require backend proxy with GITHUB_TOKEN.", 403);
  }
  if (repoRes.status === 404) {
    throw new RepositoryLookupError("Repository not found on GitHub (HTTP 404). If private, enable backend GitHub proxy with GITHUB_TOKEN.", 404);
  }
  if (!repoRes.ok) {
    throw new RepositoryLookupError(`GitHub API error while reading repository (HTTP ${repoRes.status}).`, repoRes.status);
  }

  const repoJson = (await repoRes.json()) as { default_branch?: string };
  const defaultBranch = repoJson.default_branch || "main";

  const wfRes = await fetch(
    `https://api.github.com/repos/${encodeURIComponent(parsed.owner)}/${encodeURIComponent(parsed.repo)}/contents/.github/workflows?ref=${encodeURIComponent(defaultBranch)}`,
    { headers: { Accept: "application/vnd.github+json" } }
  );
  if (wfRes.status === 403 || wfRes.status === 429) {
    throw new RepositoryLookupError(
      `GitHub API ${wfRes.status === 429 ? "rate limit" : "access restriction"} while listing workflows (HTTP ${wfRes.status}).`,
      wfRes.status
    );
  }
  let workflows: string[] = [];
  if (wfRes.ok) {
    const items = (await wfRes.json()) as Array<{ name?: string; type?: string }>;
    if (Array.isArray(items)) {
      workflows = items
        .filter((i) => i.type === "file" && i.name && /\.ya?ml$/i.test(i.name))
        .map((i) => i.name as string);
    }
  }

  const branchesRes = await fetch(
    `https://api.github.com/repos/${encodeURIComponent(parsed.owner)}/${encodeURIComponent(parsed.repo)}/branches?per_page=10`,
    { headers: { Accept: "application/vnd.github+json" } }
  );
  let branches = [defaultBranch];
  if (branchesRes.ok) {
    const brJson = (await branchesRes.json()) as Array<{ name?: string }>;
    if (Array.isArray(brJson) && brJson.length > 0) {
      const names = brJson.map((b) => b.name).filter(Boolean) as string[];
      branches = Array.from(new Set([defaultBranch, ...names]));
    }
  }
  return {
    owner: parsed.owner,
    repo: parsed.repo,
    suggestedId,
    defaultBranch,
    branches,
    workflows,
    source: "github-public",
    notFoundOrEmpty: workflows.length === 0,
  };
}
