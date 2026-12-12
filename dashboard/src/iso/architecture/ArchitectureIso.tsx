import React, { useEffect, useMemo, useState } from "react";
import { computeCanonicalDigestHex, computeGateSequenceSummary } from "../sequence/sequenceData";
import { StageFlow } from "../StageFlow";
import { ARCH_GATES, type GateStageSpec } from "./graph";

const OBJECTS = ["file", "tree", "gate", "score", "record", "action"] as const;
const CAPTIONS = [
  ["Workflow files", "Secrets and artifacts"],
  ["Parse workflow", "Map jobs and steps"],
  ["Apply detectors", "Check inputs"],
  ["Score exposure", "Evaluate CI gate"],
  ["Store findings", "Record decisions"],
  ["Apply CI policy", "Triage in console"],
] as const;

export function ArchitectureIso({ tracingFinding, onSelectGate }: {
  tracingFinding: boolean;
  onSelectGate: (id: GateStageSpec["id"]) => void;
}) {
  const summary = useMemo(() => computeGateSequenceSummary(), []);
  const [digest, setDigest] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    computeCanonicalDigestHex(summary.canonicalPayload).then((value) => {
      if (active) setDigest(value);
    }).catch(() => {});
    return () => { active = false; };
  }, [summary.canonicalPayload]);
  const stages = ARCH_GATES.map((gate, index) => ({
    id: gate.id,
    title: gate.title,
    caption: index === 3 ? `Risk ${summary.analysis.risk.score}/100` : CAPTIONS[index][0],
    detail: index === 3 ? `Threshold ${summary.threshold}` : CAPTIONS[index][1],
    score: index === 3 ? { value: summary.analysis.risk.score, threshold: summary.threshold } : undefined,
    digest: index === 4 ? digest ?? undefined : undefined,
    object: OBJECTS[index],
  }));
  return <StageFlow name="architecture" stages={stages}
    label="PipelineGuard architecture" trace={tracingFinding}
    onSelect={(id) => {
      const gate = ARCH_GATES.find((stage) => stage.id === id);
      if (gate) onSelectGate(gate.id);
    }} />;
}
