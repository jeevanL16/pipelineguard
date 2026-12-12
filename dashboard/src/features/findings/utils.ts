import { lookupRule } from "../../rules/registry";
import type { Rule, Severity } from "../../rules/schemas";
import { SEVERITY_META } from "../../rules/severity";
import type { ApiAuditLog, ApiPipeline, ApiSecurityEvent } from "../../services/api";

const EVENT_TYPE_RULE_MAP: Record<string, string> = {
  COMMAND_INJECTION: "PG-WF-001",
  SCRIPT_INJECTION: "PG-WF-001",
  GITHUB_SCRIPT_INJECTION: "PG-WF-002",
  GITHUB_ENV_INJECTION: "PG-WF-003",
  MISSING_PERMISSIONS: "PG-WF-004",
  EXCESSIVE_PERMISSIONS: "PG-WF-005",
  PWN_REQUEST: "PG-WF-006",
  SECRETS_INHERIT: "PG-WF-007",
  CURL_PIPE_SHELL: "PG-WF-008",
  SUPPLY_CHAIN_UNPINNED: "PG-WF-019",
  CHECKOUT_PERSIST_CREDS: "PG-WF-020",
  SECRET_ECHO: "PG-WF-021",
};

export interface OffendingLine {
  lineNumber?: number;
  lineText: string;
}

export interface OffendingEvidence extends OffendingLine {
  filePath?: string | null;
  fromDescription: boolean;
}

export interface PipelineRiskSummary {
  pipelineId: string;
  name: string;
  repository?: string | null;
  branch?: string | null;
  openCount: number;
  maxScore: number;
  worstSeverity: Severity | "PASS";
}

export function inferRuleForEvent(evt: ApiSecurityEvent): Rule | null {
  const direct = /PG-WF-\d{3}/i.exec(`${evt.event_type} ${evt.description}`);
  if (direct) {
    return lookupRule(direct[0].toUpperCase());
  }
  const mappedId = EVENT_TYPE_RULE_MAP[(evt.event_type || "").toUpperCase()];
  if (mappedId) {
    return lookupRule(mappedId);
  }
  return null;
}

/**
 * Extracts a real offending snippet strictly from event description evidence.
 * Returns null whenever no real line or snippet exists (never invents sample YAML).
 */
export function extractOffendingLine(evt: ApiSecurityEvent): OffendingLine | null {
  const ev = extractOffendingEvidence(evt);
  if (!ev) return null;
  return {
    ...(ev.lineNumber != null ? { lineNumber: ev.lineNumber } : {}),
    lineText: ev.lineText,
  };
}

/**
 * Resolves offending snippet and explicitly tracks whether it came from structured
 * columns (file_path / line_number / code_snippet) vs heuristic extraction from description.
 */
export function extractOffendingEvidence(evt: ApiSecurityEvent): OffendingEvidence | null {
  const structuredSnippet = (evt.code_snippet || "").trim();
  if (structuredSnippet) {
    return {
      ...(evt.line_number != null ? { lineNumber: evt.line_number } : {}),
      ...(evt.file_path ? { filePath: evt.file_path } : {}),
      lineText: structuredSnippet,
      fromDescription: false,
    };
  }

  const desc = (evt.description || "").trim();
  if (!desc) return null;

  // Match "... at <file> line 14: <code>" or "... line 14: <code>"
  const lineColonMatch = /(?:^|\s)line\s+(\d+)\s*:\s*(.+)$/i.exec(desc);
  if (lineColonMatch && lineColonMatch[2].trim().length > 0) {
    return {
      lineNumber: Number(lineColonMatch[1]),
      lineText: lineColonMatch[2].trim(),
      fromDescription: true,
    };
  }

  // Match "<file>.yml:14: <code>"
  const fileLineMatch = /[^\s:]+\.ya?ml:(\d+):\s*(.+)$/i.exec(desc);
  if (fileLineMatch && fileLineMatch[2].trim().length > 0) {
    return {
      lineNumber: Number(fileLineMatch[1]),
      lineText: fileLineMatch[2].trim(),
      fromDescription: true,
    };
  }

  // Multi-line evidence inside description
  const lines = desc.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (lines.length >= 2) {
    const linePrefix = /^L?(\d+)[:\s]+(.+)$/.exec(lines[1]);
    if (linePrefix) {
      return {
        lineNumber: Number(linePrefix[1]),
        lineText: linePrefix[2].trim(),
        fromDescription: true,
      };
    }
    return { lineText: lines[1], fromDescription: true };
  }

  // Inline YAML / command fragment marker (e.g. "run: ...", "uses: ...", "ref: ...", "permissions: ...")
  const yamlInline = /\b(run|uses|ref|permissions|with|env)\s*:\s*(.+)$/i.exec(desc);
  if (yamlInline) {
    return { lineText: `${yamlInline[1]}: ${yamlInline[2].trim()}`, fromDescription: true };
  }

  return null;
}

/**
 * Splits description into a clean human headline plus real offending snippet (if present).
 * Keeps full headline untouched when no snippet exists.
 */
export function splitFindingDescription(evt: ApiSecurityEvent): {
  headline: string;
  snippet: OffendingLine | null;
} {
  const snippet = extractOffendingLine(evt);
  const desc = (evt.description || "").trim();
  if (!snippet || !desc) {
    return { headline: desc, snippet };
  }

  const linePrefixMatch = /\s+(?:at\s+[^\s:]+\s+)?line\s+\d+\s*:.*$/i.exec(desc);
  if (linePrefixMatch && linePrefixMatch.index > 10) {
    const headline = desc.slice(0, linePrefixMatch.index).trim().replace(/[.:,\s]+$/, "");
    if (headline.length > 0) {
      return { headline, snippet };
    }
  }

  const fileColonMatch = /\s+[^\s:]+\.ya?ml:\d+:.*$/i.exec(desc);
  if (fileColonMatch && fileColonMatch.index > 10) {
    const headline = desc.slice(0, fileColonMatch.index).trim().replace(/[.:,\s]+$/, "");
    if (headline.length > 0) {
      return { headline, snippet };
    }
  }

  const lines = desc.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (lines.length >= 2) {
    return { headline: lines[0], snippet };
  }

  return { headline: desc, snippet };
}

export function buildEvidenceYamlForEvent(evt: ApiSecurityEvent): {
  code: string;
  flaggedLine: number;
  fromDescription: boolean;
  filePath?: string | null;
  lineNumber?: number;
} | null {
  const realSnippet = extractOffendingEvidence(evt);
  if (!realSnippet) return null;
  const fileLabel = evt.file_path ? ` | File: ${evt.file_path}` : "";
  const code = [
    `# Source: ${evt.source} | Pipeline: ${evt.pipeline_id || "global"}${fileLabel}`,
    realSnippet.lineNumber
      ? `# Flagged line ${realSnippet.lineNumber}`
      : `# Evidence snippet`,
    realSnippet.lineText,
  ].join("\n");
  return {
    code,
    flaggedLine: 3,
    fromDescription: realSnippet.fromDescription,
    filePath: evt.file_path,
    lineNumber: realSnippet.lineNumber,
  };
}

export function formatShortAge(iso?: string | null, nowMs: number = Date.now()): string {
  if (!iso) return "0m";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "0m";
  const diffSec = Math.max(0, Math.floor((nowMs - ts) / 1000));
  if (diffSec < 60) return `${diffSec}s`;
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  return `${days}d`;
}

export function formatOpenDurationPhrase(iso?: string | null, nowMs: number = Date.now()): string {
  if (!iso) return "Open just now";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "Open";
  const diffSec = Math.max(0, Math.floor((nowMs - ts) / 1000));
  const mins = Math.floor(diffSec / 60);
  if (mins < 1) return "Open just now";
  if (mins < 60) return `Open for ${mins} ${mins === 1 ? "minute" : "minutes"}`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `Open for ${hours} ${hours === 1 ? "hour" : "hours"}`;
  const days = Math.floor(hours / 24);
  return `Open for ${days} ${days === 1 ? "day" : "days"}`;
}

export function formatRelativeTimeAgo(iso?: string | null, nowMs: number = Date.now()): string {
  if (!iso) return "—";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.max(0, Math.floor((nowMs - ts) / 1000));
  if (diffSec < 45) return "just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

/**
 * Computes age bar fill ratio (0..1 over a 7-day ceiling per Gatehouse §4).
 */
export function getAgeFillFraction(iso?: string | null, nowMs: number = Date.now()): number {
  if (!iso) return 0.1;
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return 0.1;
  const days = Math.max(0, (nowMs - ts) / 86_400_000);
  return Math.min(1, Math.max(0.08, days / 7));
}

export function groupPipelineRiskSummaries(
  pipelines: readonly ApiPipeline[],
  events: readonly ApiSecurityEvent[]
): PipelineRiskSummary[] {
  const openEvents = events.filter((e) => e.status === "OPEN" || e.status === "INVESTIGATING");
  const byPipe = new Map<string, ApiSecurityEvent[]>();

  for (const p of pipelines) {
    byPipe.set(p.pipeline_id, []);
  }
  for (const evt of openEvents) {
    const pid = evt.pipeline_id || "global";
    const list = byPipe.get(pid) ?? [];
    list.push(evt);
    byPipe.set(pid, list);
  }

  const pipeLookup = new Map(pipelines.map((p) => [p.pipeline_id, p]));
  const rows: PipelineRiskSummary[] = [];

  for (const [pipelineId, pipeEvents] of byPipe.entries()) {
    const meta = pipeLookup.get(pipelineId);
    if (pipeEvents.length === 0) {
      rows.push({
        pipelineId,
        name: meta?.name ?? pipelineId,
        repository: meta?.repository,
        branch: meta?.branch,
        openCount: 0,
        maxScore: 0,
        worstSeverity: "PASS",
      });
      continue;
    }

    let maxScore = 0;
    let worstSeverity: Severity = "INFO";
    let worstOrder = 99;
    for (const evt of pipeEvents) {
      const score = Math.round(evt.risk_score ?? 0);
      if (score > maxScore) maxScore = score;
      const sevKey = (evt.severity || "INFO").toUpperCase() as Severity;
      const order = SEVERITY_META[sevKey]?.order ?? 99;
      if (order < worstOrder) {
        worstOrder = order;
        worstSeverity = sevKey in SEVERITY_META ? sevKey : "INFO";
      }
    }

    rows.push({
      pipelineId,
      name: meta?.name ?? pipelineId,
      repository: meta?.repository,
      branch: meta?.branch,
      openCount: pipeEvents.length,
      maxScore,
      worstSeverity,
    });
  }

  return rows.sort((a, b) => {
    if (b.maxScore !== a.maxScore) return b.maxScore - a.maxScore;
    if (b.openCount !== a.openCount) return b.openCount - a.openCount;
    return a.pipelineId.localeCompare(b.pipelineId);
  });
}

export function normalizeRepoKey(repository?: string | null, branch?: string | null): string | null {
  if (!repository) return null;
  try {
    const u = new URL(repository.trim());
    const path = u.pathname.replace(/\/+$/, "").replace(/\.git$/i, "").toLowerCase();
    const effBranch = (branch || "main").trim().toLowerCase();
    return `${u.protocol.toLowerCase()}//${u.host.toLowerCase()}${path}#${effBranch}`;
  } catch {
    return `${repository.trim().toLowerCase()}#${(branch || "main").trim().toLowerCase()}`;
  }
}

export function formatAuditTransitionSummary(entry: ApiAuditLog): string {
  const next = (entry.new_status || "").toUpperCase();
  let summary: string;
  if (!entry.previous_status && next === "OPEN") {
    summary = `${entry.event_id} opened`;
  } else if (next === "RESOLVED") {
    summary = `${entry.event_id} marked resolved`;
  } else if (next === "FALSE_POSITIVE") {
    summary = `${entry.event_id} marked false positive`;
  } else {
    summary = `${entry.event_id} set to ${next.toLowerCase().replace(/_/g, " ")}`;
  }
  return entry.reason ? `${summary} (${entry.reason})` : summary;
}

export function formatIsoDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function formatIsoDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatUtcIso(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.toISOString()} UTC`;
}

export interface TriageTier {
  id: "now" | "investigate" | "info";
  name: string;
  events: ApiSecurityEvent[];
}

export function groupTriageFindings(events: readonly ApiSecurityEvent[], threshold: number): TriageTier[] {
  const tiers: TriageTier[] = [
    { id: "now", name: "Act now", events: [] },
    { id: "investigate", name: "Investigate", events: [] },
    { id: "info", name: "Info", events: [] },
  ];
  for (const event of events) {
    const severity = event.severity.toUpperCase();
    const tier = event.risk_score >= threshold || severity === "CRITICAL" || severity === "HIGH"
      ? tiers[0] : severity === "MEDIUM" ? tiers[1] : tiers[2];
    tier.events.push(event);
  }
  return tiers;
}

export function suggestFindingDiff(ruleId: string | undefined, snippet: string | undefined): string | null {
  if (!snippet || /[\r\n]/.test(snippet)) return null;
  if (ruleId === "PG-WF-005" && /^permissions:\s*write-all\s*$/.test(snippet)) {
    return `-${snippet}
+permissions:
+  contents: read`;
  }
  if (ruleId === "PG-WF-019") {
    const match = /^(-?\s*uses:\s*)([\w.-]+\/[\w./-]+)@([^\s#]+)(.*)$/.exec(snippet);
    if (match) return `-${snippet}
+${match[1]}${match[2]}@REVIEWED_ACTION_COMMIT_SHA${match[4]}`;
  }
  return null;
}
