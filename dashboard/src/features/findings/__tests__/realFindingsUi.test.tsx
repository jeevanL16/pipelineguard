import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../../ui";
import type { ApiPipeline, ApiSecurityEvent } from "../../../services/api";
import { FeaturedFindingCard } from "../components/FeaturedFindingCard";
import { FindingsTable } from "../components/FindingsTable";
import { buildEvidenceYamlForEvent, extractOffendingEvidence } from "../utils";
import { PipelinesPage } from "../../pipelines/PipelinesPage";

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

  it("2b/2c: PipelinesPage renders Scan all button, missing GITHUB_TOKEN warning, and 429 stop banner", () => {
    const qc = new QueryClient();
    const rateLimitedPipe: ApiPipeline = {
      id: 1,
      pipeline_id: "pipe-ratelimited",
      name: "Rate Limited Repo",
      repository: "https://github.com/acme/repo-one",
      branch: "main",
      status: "ACTIVE",
      is_demo: false,
      last_scan_status: "failed",
      last_scan_error:
        "Stopped Scan All cleanly after GitHub API rate limit (HTTP 429). Configure a fine-grained read-only GITHUB_TOKEN or retry later.",
      last_scan_files: 0,
      created_at: "2026-12-12T00:00:00Z",
    };
    qc.setQueryData(["pipelines"], [rateLimitedPipe]);
    qc.setQueryData(["events", "all"], []);
    qc.setQueryData(["scanConfig"], {
      github_token_configured: false,
      token_env_var: "GITHUB_TOKEN",
      unauthenticated_limit_per_hour: 60,
      unscanned_count: 0,
    });

    const html = renderToStaticMarkup(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/pipelines"]}>
          <ToastProvider>
            <Routes>
              <Route element={<Outlet context={{ openConnectDialog: vi.fn() }} />}>
                <Route path="/app/pipelines" element={<PipelinesPage />} />
              </Route>
            </Routes>
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );
    expect(html).toContain("Scan all pipelines");
    expect(html).toContain("60 req/hr GitHub limit");
    expect(html).toContain("GitHub API rate limit (HTTP 429) reached");
    expect(html).toContain("Stopped Scan All cleanly");
  });
});
