import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ToastProvider } from "../../../ui";
import type { ApiSecurityEvent } from "../../../services/api";
import { FeaturedFindingCard } from "../components/FeaturedFindingCard";
import { FindingsTable } from "../components/FindingsTable";
import { buildEvidenceYamlForEvent, extractOffendingEvidence } from "../utils";

describe("R1/R6 findings UI attribution, Demo badge, and evidence separation", () => {
  it("R6: tracks structured file:line vs description fallback without generating generic fake diffs", () => {
    const structuredEvt: ApiSecurityEvent = {
      id: 10,
      event_id: "EVT-REAL-1",
      pipeline_id: "pipe-vuln-repo",
      source: "workflow",
      event_type: "PG-WF-001",
      severity: "CRITICAL",
      risk_score: 95,
      status: "OPEN",
      description: "Untrusted context github.event.issue.body in run step.",
      file_path: ".github/workflows/pr.yml",
      line_number: 18,
      code_snippet: 'run: echo "${{ github.event.issue.body }}"',
      fingerprint: "a".repeat(64),
      commit_sha: "1234567890abcdef",
      is_demo: false,
      timestamp: "2026-12-11T10:00:00Z",
      created_at: "2026-12-11T10:00:00Z",
    };

    const structuredInfo = extractOffendingEvidence(structuredEvt);
    expect(structuredInfo?.fromDescription).toBe(false);
    expect(structuredInfo?.filePath).toBe(".github/workflows/pr.yml");
    const ev = buildEvidenceYamlForEvent(structuredEvt);
    expect(ev?.fromDescription).toBe(false);
    expect(ev?.code).toContain("File: .github/workflows/pr.yml");
    expect(ev?.code).toContain("Flagged line 18");

    const plainEvt: ApiSecurityEvent = {
      id: 12,
      event_id: "EVT-PLAIN-1",
      pipeline_id: "pipe-vuln-repo",
      source: "workflow",
      event_type: "PG-WF-004",
      severity: "MEDIUM",
      risk_score: 55,
      status: "OPEN",
      description: "Missing top-level permissions block in workflow definition.",
      is_demo: false,
      created_at: "2026-12-11T10:00:00Z",
    };
    expect(extractOffendingEvidence(plainEvt)).toBeNull();
    expect(buildEvidenceYamlForEvent(plainEvt)).toBeNull();

    const htmlReal = renderToStaticMarkup(
      <MemoryRouter>
        <ToastProvider>
          <FeaturedFindingCard finding={structuredEvt} onOpenEvidence={() => undefined} />
        </ToastProvider>
      </MemoryRouter>
    );
    expect(htmlReal).toContain(".github/workflows/pr.yml:18");
    expect(htmlReal).not.toContain("extracted from description");
    expect(htmlReal).not.toContain(">Demo<");
  });

  it("R1/R6: labels demo rows and description-extracted snippets explicitly", () => {
    const legacyDemoEvt: ApiSecurityEvent = {
      id: 11,
      event_id: "EVT-PG-002",
      pipeline_id: "pipe-payments-api",
      source: "secrets",
      event_type: "POTENTIAL_SECRET_EXPOSURE",
      severity: "CRITICAL",
      risk_score: 92,
      status: "OPEN",
      description: 'Credential leak at ci.yml line 9: run: echo "KEY=***"',
      is_demo: true,
      timestamp: "2026-12-11T10:00:00Z",
      created_at: "2026-12-11T10:00:00Z",
    };

    const cardHtml = renderToStaticMarkup(
      <MemoryRouter>
        <ToastProvider>
          <FeaturedFindingCard finding={legacyDemoEvt} onOpenEvidence={() => undefined} />
        </ToastProvider>
      </MemoryRouter>
    );
    expect(cardHtml).toContain("extracted from description");
    expect(cardHtml).toContain(">Demo<");

    const tableHtml = renderToStaticMarkup(
      <MemoryRouter>
        <ToastProvider>
          <FindingsTable
            events={[legacyDemoEvt]}
            loading={false}
            onSelectFinding={() => undefined}
            onStatusChange={async () => undefined}
          />
        </ToastProvider>
      </MemoryRouter>
    );
    expect(tableHtml).toContain(">Demo<");
  });
});
