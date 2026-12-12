import React, { useState } from "react";
import { Badge, CodePanel, Panel, Tabs, type TabItem } from "../../../ui";
import { AttackPathIso } from "../../../iso/incident/AttackPathIso";
import { INCIDENT_PATHS, type IncidentPathSpec } from "./incidentPaths";

const INCIDENT_TABS: readonly TabItem[] = [
  {
    value: "unpinned-action",
    label: "Mutable action tag",
    content: (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-5 space-y-3">
          <Badge severity="HIGH" />
          <h3 className="pg-headline-sm text-[var(--pg-text)] m-0">
            A third-party action moves under a floating tag
          </h3>
          <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
            Pinning to <span className="pg-code-sm">@v3</span> lets upstream maintainers retarget the tag to compromised code after you reviewed it. Rule <span className="pg-code-sm text-[var(--pg-text)]">PG-WF-019</span> requires an immutable 40-character commit SHA.
          </p>
        </div>
        <div className="lg:col-span-7">
          <CodePanel
            wrap
            forceDark
            title=".github/workflows/deploy.yml"
            code={`- uses: vendor/deploy-action@v3\n- uses: vendor/deploy-action@0123456789abcdef0123456789abcdef01234567 # v3`}
            lineAnnotations={{
              1: { diff: "removed" },
              2: { diff: "added" },
            }}
          />
        </div>
      </div>
    ),
  },
  {
    value: "exposed-secret",
    label: "Secret written to logs",
    content: (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-5 space-y-3">
          <Badge severity="HIGH" />
          <h3 className="pg-headline-sm text-[var(--pg-text)] m-0">
            A secret expression is printed inside a shell step
          </h3>
          <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
            Interpolating secrets into <span className="pg-code-sm">echo</span> or shell trace output exposes credentials in logs and downstream artifacts. Flagged by <span className="pg-code-sm text-[var(--pg-text)]">PG-WF-021</span> and secret scanning.
          </p>
        </div>
        <div className="lg:col-span-7">
          <CodePanel
            wrap
            forceDark
            title=".github/workflows/publish.yml"
            code={`- run: echo "token=\${{ secrets.NPM_TOKEN }}"\n- run: npm publish --access public\n  env:\n    NODE_AUTH_TOKEN: \${{ secrets.NPM_TOKEN }}`}
            lineAnnotations={{
              1: { severity: "HIGH" },
              2: { diff: "added" },
              3: { diff: "added" },
              4: { diff: "added" },
            }}
          />
        </div>
      </div>
    ),
  },
  {
    value: "tampered-artifact",
    label: "Tampered artifact digest",
    content: (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-5 space-y-3">
          <Badge severity="CRITICAL" />
          <h3 className="pg-headline-sm text-[var(--pg-text)] m-0">
            Published artifact does not match the built digest
          </h3>
          <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
            PipelineGuard compares the SHA-256 of the produced binary against the expected digest stored outside the build directory and blocks promotion on mismatch.
          </p>
        </div>
        <Panel className="lg:col-span-7 space-y-3 pg-force-dark">
          <div className="flex items-center justify-between gap-3 py-2 border-b border-[var(--pg-line)]">
            <span className="pg-body-sm text-[var(--pg-text-muted)]">Built in CI runner</span>
            <span className="pg-code-sm text-[var(--pg-pass)]">9f2c41ab07de</span>
          </div>
          <div className="flex items-center justify-between gap-3 py-2 border-b border-[var(--pg-line)]">
            <span className="pg-body-sm text-[var(--pg-text-muted)]">Published package</span>
            <span className="pg-code-sm text-[var(--pg-critical)]">4d80e2c91a3f</span>
          </div>
          <div className="flex items-center justify-between gap-3 pt-1">
            <span className="pg-label-sm text-[var(--pg-text-muted)]">Decision</span>
            <Badge severity="CRITICAL" label="Mismatch blocked" />
          </div>
        </Panel>
      </div>
    ),
  },
];

export function IncidentTabsSection() {
  const [activeTab, setActiveTab] = useState<string>(INCIDENT_PATHS[0].id);
  const [guardEnabled, setGuardEnabled] = useState<boolean>(false);

  const currentPath: IncidentPathSpec =
    INCIDENT_PATHS.find((p) => p.id === activeTab) ?? INCIDENT_PATHS[0];

  return (
    <section
      id="incidents"
      className="pg-container space-y-6 scroll-mt-20"
    >
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div className="max-w-[40rem] space-y-2">
          <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
            How pipelines get compromised
          </h2>
          <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
            Each attack stage leaves verifiable evidence in workflow files, logs, or digests.
          </p>
        </div>

        <div
          role="group"
          aria-label="Incident gate simulation mode"
          className="pg-segmented self-start"
        >
          <button
            type="button"
            aria-pressed={!guardEnabled}
            onClick={() => setGuardEnabled(false)}
            className={`h-7 px-3 rounded-[4px] pg-label-sm cursor-pointer transition-colors duration-120 ${
              !guardEnabled
                ? "bg-[var(--pg-raised)] text-[var(--pg-text)]"
                : "text-[var(--pg-text-muted)] hover:text-[var(--pg-text)]"
            }`}
          >
            Without guard
          </button>
          <button
            type="button"
            aria-pressed={guardEnabled}
            onClick={() => setGuardEnabled(true)}
            className={`h-7 px-3 rounded-[4px] pg-label-sm cursor-pointer transition-colors duration-120 ${
              guardEnabled
                ? "bg-[var(--pg-raised)] text-[var(--pg-primary)]"
                : "text-[var(--pg-text-muted)] hover:text-[var(--pg-text)]"
            }`}
          >
            With guard
          </button>
        </div>
      </div>

      <Panel className="space-y-5">
        <AttackPathIso pathSpec={currentPath} guardEnabled={guardEnabled} />
        <div className="flex flex-wrap items-center gap-2 border-b border-[var(--pg-line)] pb-4">
          <Badge severity={guardEnabled ? "PASS" : currentPath.severity}
            label={guardEnabled ? currentPath.gateActionLabel : "Unblocked compromise path"} />
          <p className="pg-body-sm pg-muted">
            {guardEnabled ? `Stopped at ${currentPath.ruleId} (${currentPath.cwe}).` : currentPath.compromisedOutcome}
          </p>
        </div>

        <Tabs
          items={INCIDENT_PATHS.map((p, idx) => ({
            ...INCIDENT_TABS[idx],
            content: <div key={p.id} className="pg-crossfade" data-motion-scope>{INCIDENT_TABS[idx].content}</div>,
            value: p.id,
            label: p.tabLabel,
          }))}
          value={activeTab}
          onValueChange={setActiveTab}
        />

      </Panel>
    </section>
  );
}
