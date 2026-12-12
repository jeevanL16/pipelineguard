import { describe, expect, it } from "vitest";
import type { ApiAuditLog, ApiPipeline, ApiSecurityEvent } from "../../../services/api";
import {
  extractOffendingLine,
  formatAuditTransitionSummary,
  getAgeFillFraction,
  groupPipelineRiskSummaries,
  groupTriageFindings,
  splitFindingDescription,
  suggestFindingDiff,
} from "../utils";
import { isSecretSecurityEvent } from "../../secrets/SecretsPage";

const baseEvent: ApiSecurityEvent = {
  id: 1,
  event_id: "EVT-PG-002",
  pipeline_id: "pipe-payments-api",
  source: "secret",
  event_type: "PG-SEC-001",
  severity: "CRITICAL",
  risk_score: 92,
  status: "OPEN",
  description: 'AWS Access Key ID pattern detected at deploy.yml line 14: run: echo "AWS_ACCESS_KEY_ID=AKIA***"',
  timestamp: "2026-11-25T10:00:00Z",
  created_at: "2026-11-25T10:00:00Z",
};

describe("findings utils for Gatehouse D1 primitives", () => {
  it("extracts real line numbers and snippets when present and returns null otherwise", () => {
    const withLine = extractOffendingLine(baseEvent);
    expect(withLine).toEqual({
      lineNumber: 14,
      lineText: 'run: echo "AWS_ACCESS_KEY_ID=AKIA***"',
    });

    const plainDesc: ApiSecurityEvent = {
      ...baseEvent,
      description: "Repository lacks signed workflow provenance policy",
    };
    expect(extractOffendingLine(plainDesc)).toBeNull();
    expect(splitFindingDescription(baseEvent).headline).toBe(
      "AWS Access Key ID pattern detected"
    );
    expect(splitFindingDescription(plainDesc)).toEqual({
      headline: "Repository lacks signed workflow provenance policy",
      snippet: null,
    });
  });

  it("groups pipeline risks highest-first and marks clean pipelines with openCount 0", () => {
    const pipelines: ApiPipeline[] = [
      { id: 1, pipeline_id: "pipe-payments-api", name: "pipe-payments-api", status: "ACTIVE" },
      { id: 2, pipeline_id: "pipe-release-ci", name: "pipe-release-ci", status: "ACTIVE" },
    ];
    const resolvedEvt: ApiSecurityEvent = {
      ...baseEvent,
      id: 2,
      event_id: "PG-WF-020",
      pipeline_id: "pipe-release-ci",
      status: "RESOLVED",
      risk_score: 80,
    };

    const grouped = groupPipelineRiskSummaries(pipelines, [baseEvent, resolvedEvt]);
    expect(grouped).toHaveLength(2);
    expect(grouped[0]).toMatchObject({
      pipelineId: "pipe-payments-api",
      maxScore: 92,
      worstSeverity: "CRITICAL",
      openCount: 1,
    });
    expect(grouped[1]).toMatchObject({
      pipelineId: "pipe-release-ci",
      maxScore: 0,
      worstSeverity: "PASS",
      openCount: 0,
    });
  });

  it("puts a gate-blocking low finding ahead of findings below the gate", () => {
    const event = (id: number, severity: ApiSecurityEvent["severity"], risk_score: number): ApiSecurityEvent => (
      { ...baseEvent, id, severity, risk_score }
    );
    const tiers = groupTriageFindings([
      event(1, "CRITICAL", 92), event(2, "HIGH", 60), event(3, "LOW", 70),
      event(4, "MEDIUM", 45), event(5, "LOW", 20),
    ], 70);
    expect(tiers.map(({ events }) => events.map(({ id }) => id))).toEqual([[1, 2, 3], [4], [5]]);
  });

  it("grounds pinning guidance in the stored reference and leaves the commit for review", () => {
    expect(suggestFindingDiff("PG-WF-019", "  uses: actions/checkout@v4 # review")).toBe(
      "-  uses: actions/checkout@v4 # review\n+  uses: actions/checkout@REVIEWED_ACTION_COMMIT_SHA # review",
    );
    expect(suggestFindingDiff("PG-WF-019", undefined)).toBeNull();
  });

  it("formats audit decision summaries and clamps 7-day age fill fractions", () => {
    const now = Date.parse("2026-11-27T12:00:00Z");
    expect(getAgeFillFraction("2026-11-20T12:00:00Z", now)).toBe(1);
    expect(getAgeFillFraction("2026-11-27T11:30:00Z", now)).toBe(0.08);

    const log: ApiAuditLog = {
      id: 1,
      event_id: "PG-WF-005",
      previous_status: "OPEN",
      new_status: "INVESTIGATING",
      actor: "j.patel",
      changed_at: "2026-11-27T11:57:00Z",
    };
    expect(formatAuditTransitionSummary(log)).toBe("PG-WF-005 set to investigating");
  });

  it("matches secret findings across singular and PG-SEC event conventions", () => {
    expect(isSecretSecurityEvent(baseEvent)).toBe(true);
    expect(
      isSecretSecurityEvent({
        ...baseEvent,
        source: "workflow",
        event_type: "PG-WF-006",
        description: "Unsafe pull_request_target checkout",
      })
    ).toBe(false);
  });
});
