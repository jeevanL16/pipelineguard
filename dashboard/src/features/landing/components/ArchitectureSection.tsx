import React, { useState } from "react";
import { Route } from "lucide-react";
import { Button, Panel } from "../../../ui";
import { ARCH_GATES, getArchNode, type GateStageSpec } from "../../../iso/architecture/graph";
import { ArchitectureIso } from "../../../iso/architecture/ArchitectureIso";

export function ArchitectureSection() {
  const [selectedGateId, setSelectedGateId] = useState<GateStageSpec["id"] | null>(null);
  const [tracingFinding, setTracingFinding] = useState(false);
  const gate = ARCH_GATES.find(({ id }) => id === selectedGateId);

  return (
    <section id="architecture" className="pg-container space-y-4">
      <div className="flex flex-wrap justify-between items-end gap-3">
        <header className="pg-section-heading">
          <h2 className="pg-headline-lg">How detection connects to triage</h2>
          <p className="pg-body-md pg-muted">Follow a finding from incoming workflow data to a recorded decision.</p>
        </header>
        <Button variant="secondary" size="compact" aria-pressed={tracingFinding} onClick={() => setTracingFinding((value) => !value)}>
          <Route size={16} strokeWidth={1.5} aria-hidden="true" />{tracingFinding ? "Clear trace" : "Trace a finding"}
        </Button>
      </div>
      <ArchitectureIso tracingFinding={tracingFinding} onSelectGate={setSelectedGateId} />
      {gate && <Panel padding="md">
        <div className="flex flex-wrap justify-between items-center gap-2">
          <h3 className="pg-headline-sm">{gate.title}</h3>
          <Button variant="ghost" size="compact" onClick={() => setSelectedGateId(null)}>Close stage details</Button>
        </div>
        <ul className="list-none grid gap-3 sm:grid-cols-2 mt-2">
          {gate.nodeIds.map(getArchNode).map((node) => node && (
            <li key={node.id}>
              <p className="pg-label-md">{node.label}</p>
              <p className="pg-body-sm pg-muted">{node.role}</p>
            </li>
          ))}
        </ul>
      </Panel>}
    </section>
  );
}
