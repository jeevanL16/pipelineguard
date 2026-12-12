import React from "react";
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
  const stages = ARCH_GATES.map((gate, index) => ({
    id: gate.id,
    title: gate.title,
    caption: CAPTIONS[index][0],
    detail: CAPTIONS[index][1],
    object: OBJECTS[index],
  }));
  return <StageFlow name="architecture" stages={stages}
    label="PipelineGuard architecture" trace={tracingFinding}
    onSelect={(id) => {
      const gate = ARCH_GATES.find((stage) => stage.id === id);
      if (gate) onSelectGate(gate.id);
    }} />;
}
