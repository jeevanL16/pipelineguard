import React from "react";
import { FlowGraph } from "../../../iso/FlowGraph";
import { repositoryFlow } from "../../../iso/flowSpecs";

export function HowItWorksSection() {
  return <section id="how-it-works" className="pg-container pg-flow-section">
    <header className="pg-section-heading">
      <h2 className="pg-headline-lg">From repository to audit log</h2>
      <p className="pg-body-md pg-muted">Follow the sample from workflow discovery to recorded evidence.</p>
    </header>
    <FlowGraph spec={repositoryFlow} />
  </section>;
}
