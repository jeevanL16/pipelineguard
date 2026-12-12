import React from "react";
import { StageFlow, type SceneStage } from "../StageFlow";
import type { GateSequenceSummary } from "./sequenceData";

export function HowItWorksIso({ summary, digestHex }: {
  summary: GateSequenceSummary;
  digestHex: string | null;
}) {
  const stages: SceneStage[] = [
    { id: "connect", title: "Connect", caption: `${summary.workflowPaths.length} workflow files`, detail: "Repository paths", object: "file" },
    { id: "scan", title: "Scan", caption: `${summary.astNodes.length} parsed nodes`, detail: `${summary.analysis.findings.length} findings`, object: "scan" },
    { id: "score", title: "Score", caption: `Risk ${summary.analysis.risk.score}/100`, detail: `Gate threshold ${summary.threshold}`, score: { value: summary.analysis.risk.score, threshold: summary.threshold }, object: "score" },
    { id: "record", title: "Record", caption: "SHA-256 digest", digest: digestHex ?? undefined, object: "record" },
  ];
  return <StageFlow name="how-it-works" label="Repository to audit log" stages={stages} />;
}
