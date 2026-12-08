import React from "react";
import { IsometricScene, type SceneStage } from "../IsometricScene";
import type { GateSequenceSummary } from "./sequenceData";

export function HowItWorksIso({ summary, digestHex }: {
  summary: GateSequenceSummary;
  digestHex: string | null;
}) {
  const stages: SceneStage[] = [
    { id: "connect", title: "Connect", caption: `${summary.workflowPaths.length} workflow files`, detail: "Repository paths", legend: "Find workflow files under .github/workflows.", tone: "neutral" },
    { id: "scan", title: "Scan", caption: `${summary.astNodes.length} parsed nodes`, detail: `${summary.analysis.findings.length} findings`, legend: "Evaluate workflow rules and map findings to source lines.", tone: "critical" },
    { id: "score", title: "Score", caption: `Risk ${summary.analysis.risk.score}/100`, detail: `Gate threshold ${summary.threshold}`, legend: "Compare the risk score with the CI gate threshold.", tone: "high" },
    { id: "record", title: "Record", caption: "Evidence digest", detail: digestHex ?? "SHA-256", legend: digestHex ? `SHA-256 evidence digest ${digestHex}` : "Compute a SHA-256 evidence digest.", tone: "primary" },
  ];
  return <IsometricScene name="how-it-works" label="Repository to audit log" stages={stages} />;
}
