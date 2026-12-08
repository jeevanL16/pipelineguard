import React from "react";
import { IsometricScene } from "../IsometricScene";
import { ARCH_GATES, type GateStageSpec } from "./graph";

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
  const stages = ARCH_GATES.map((gate, index) => ({
    id: gate.id,
    title: gate.title,
    caption: CAPTIONS[index][0],
    detail: CAPTIONS[index][1],
    legend: `${gate.line1()} ${gate.line2()}`,
    tone: tracingFinding && index < 4 ? "critical" as const : gate.packetTone,
  }));
  return <IsometricScene key={String(tracingFinding)} name="architecture" stages={stages}
    label="PipelineGuard architecture" autoPlay={tracingFinding}
    onSelect={(id) => {
      const gate = ARCH_GATES.find((stage) => stage.id === id);
      if (gate) onSelectGate(gate.id);
    }} />;
}
