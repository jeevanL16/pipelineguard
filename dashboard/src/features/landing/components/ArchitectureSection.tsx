import React from "react";
import { FlowGraph } from "../../../iso/FlowGraph";
import { detectionFlow } from "../../../iso/flowSpecs";

export function ArchitectureSection() {
  return <section id="architecture" className="pg-container pg-flow-section">
    <header className="pg-section-heading">
      <h2 className="pg-headline-lg">How detection connects to triage</h2>
      <p className="pg-body-md pg-muted">Inspect each stage of the sample scan and see where a finding becomes a gate decision.</p>
    </header>
    <FlowGraph spec={detectionFlow} />
  </section>;
}
