import React, { useState } from "react";
import { FlowGraph } from "../../../iso/FlowGraph";
import { incidentFlow } from "../../../iso/flowSpecs";

const modes = [incidentFlow(false), incidentFlow(true)] as const;

export function IncidentTabsSection() {
  const [guarded, setGuarded] = useState(false);
  return <section id="incidents" className="pg-container pg-flow-section scroll-mt-20">
    <header className="pg-section-heading">
      <h2 className="pg-headline-lg">How pipelines get compromised</h2>
      <p className="pg-body-md pg-muted">Follow a mutable action through the CI gate in the sample workflow.</p>
    </header>
    <div className="pg-segmented" role="group" aria-label="Incident gate simulation mode">
      <button type="button" aria-pressed={!guarded} onClick={() => setGuarded(false)}>Without guard</button>
      <button type="button" aria-pressed={guarded} onClick={() => setGuarded(true)}>With guard</button>
    </div>
    <div key={String(guarded)} className="pg-crossfade" data-motion-scope>
      <FlowGraph spec={modes[guarded ? 1 : 0]} />
    </div>
  </section>;
}
