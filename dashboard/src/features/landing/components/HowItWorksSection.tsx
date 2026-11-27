import React, { useEffect, useMemo, useState } from "react";
import { RotateCcw } from "lucide-react";
import { Badge, Button, Panel } from "../../../ui";
import {
  computeCanonicalDigestHex,
  computeGateSequenceSummary,
} from "../../../iso/sequence/sequenceData";
import { HowItWorksIso } from "../../../iso/sequence/HowItWorksIso";

const STEPS = [
  {
    number: "1",
    name: "Connect",
    detail: "Point PipelineGuard at a GitHub repository URL and verify workflow file paths before saving.",
  },
  {
    number: "2",
    name: "Scan",
    detail: "Inspect workflow ASTs for injection, overly broad tokens, mutable action refs, and leaked secrets.",
  },
  {
    number: "3",
    name: "Score",
    detail: "Compute deterministic 0–100 risk scores from rule severity weights, confidence, and trigger exposure.",
  },
  {
    number: "4",
    name: "Record",
    detail: "Log findings, SHA-256 build digests, and every analyst status transition to an immutable audit log.",
  },
] as const;

export function HowItWorksSection() {
  const summary = useMemo(() => computeGateSequenceSummary(), []);
  const [digestHex, setDigestHex] = useState<string | null>(null);
  const [replayTrigger, setReplayTrigger] = useState(0);

  useEffect(() => {
    let active = true;
    computeCanonicalDigestHex(summary.canonicalPayload).then((hex) => {
      if (active) setDigestHex(hex);
    });
    return () => {
      active = false;
    };
  }, [summary.canonicalPayload]);

  const sequenceFallbackGrid = (
    <Panel padding="md">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="p-3 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-canvas)] space-y-1">
          <div className="pg-label-sm text-[var(--pg-text-muted)]">Workflow sources</div>
          <div className="pg-headline-sm text-[var(--pg-primary)] pg-tnum">
            {summary.workflowPaths.length} files
          </div>
          <div className="pg-code-sm text-[var(--pg-text-muted)] truncate">
            {summary.workflowPaths[0]}
          </div>
        </div>

        <div className="p-3 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-canvas)] space-y-1">
          <div className="pg-label-sm text-[var(--pg-text-muted)]">Parsed AST tree</div>
          <div className="pg-headline-sm text-[var(--pg-text)] pg-tnum">
            {summary.astNodes.length} nodes · {summary.analysis.findings.length} hits
          </div>
          <div className="pg-code-sm text-[var(--pg-critical)]">
            {summary.canonicalFindings[0]?.ruleId ?? "No findings"}
          </div>
        </div>

        <div className="p-3 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-canvas)] space-y-1">
          <div className="pg-label-sm text-[var(--pg-text-muted)]">Deterministic score</div>
          <div className="pg-headline-sm text-[var(--pg-critical)] pg-tnum">
            {summary.analysis.risk.score}/100 · Grade {summary.analysis.risk.grade}
          </div>
          <div className="pg-body-sm text-[var(--pg-text-muted)]">
            Gate threshold: {summary.threshold}
          </div>
        </div>

        <div className="p-3 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-canvas)] space-y-1">
          <div className="pg-label-sm text-[var(--pg-text-muted)]">Canonical digest</div>
          <Badge severity="PASS" label="Audit locked" />
          <div className="pg-code-sm text-[var(--pg-text)]">
            {digestHex ?? "Web Crypto"}
          </div>
        </div>
      </div>
    </Panel>
  );

  return (
    <section
      id="how-it-works"
      className="max-w-[1200px] mx-auto px-4 sm:px-6 space-y-8 scroll-mt-20"
    >
      {/* Below 1024px: clean Flat summary cards */}
      <div className="lg:hidden space-y-5">
        <div className="space-y-2 max-w-[40rem]">
          <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
            From repository to audit log
          </h2>
          <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
            Four deterministic stages run on every connected workflow change.
          </p>
        </div>
        {sequenceFallbackGrid}
      </div>

      {/* >= 1024px: Isometric 4-gate rail with heading & replay control in bottom-left empty triangle */}
      <Panel
        padding="none"
        className="hidden lg:block relative border border-[var(--pg-line)] bg-[var(--pg-canvas)] overflow-hidden"
      >
        <HowItWorksIso
          summary={summary}
          digestHex={digestHex}
          replayTrigger={replayTrigger}
        />

        <div className="absolute bottom-5 left-5 z-10 max-w-[390px] xl:max-w-[440px] space-y-3">
          <div className="space-y-1">
            <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
              From repository to audit log
            </h2>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
              Four stages parse YAML, evaluate rules, score exposure, and lock SHA-256 evidence.
            </p>
          </div>
          <Button
            variant="secondary"
            size="compact"
            onClick={() => setReplayTrigger((n) => n + 1)}
          >
            <RotateCcw size={14} strokeWidth={1.5} />
            Show sequence again
          </Button>
        </div>
      </Panel>

      {/* Canonical DOM numbered step rail */}
      <div className="relative">
        <div
          aria-hidden="true"
          className="hidden md:block absolute top-4 left-4 right-4 h-[2px] bg-[var(--pg-line)]"
        >
          <div className="pg-gate-line h-full w-full bg-[var(--pg-primary)]" />
        </div>
        <div
          aria-hidden="true"
          className="md:hidden absolute top-4 bottom-4 left-4 w-[2px] bg-[var(--pg-line)]"
        >
          <div className="pg-gate-line h-full w-full bg-[var(--pg-primary)]" />
        </div>

        <ol className="relative m-0 p-0 list-none grid grid-cols-1 md:grid-cols-4 gap-8 md:gap-6">
          {STEPS.map((step) => (
            <li key={step.number} className="flex md:block items-start gap-4">
              <div
                data-lit="true"
                className="relative z-10 w-8 h-8 rounded-[4px] border border-[var(--pg-primary)] bg-[var(--pg-raised)] text-[var(--pg-primary)] pg-data-md flex items-center justify-center shrink-0"
              >
                {step.number}
              </div>
              <div className="md:mt-4 space-y-1.5">
                <h3 className="pg-headline-sm text-[var(--pg-text)] m-0">{step.name}</h3>
                <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">{step.detail}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
