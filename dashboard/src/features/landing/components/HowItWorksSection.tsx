import React, { useEffect, useMemo, useState } from "react";
import { computeCanonicalDigestHex, computeGateSequenceSummary } from "../../../iso/sequence/sequenceData";
import { HowItWorksIso } from "../../../iso/sequence/HowItWorksIso";

export function HowItWorksSection() {
  const summary = useMemo(() => computeGateSequenceSummary(), []);
  const [digestHex, setDigestHex] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    computeCanonicalDigestHex(summary.canonicalPayload).then((hex) => {
      if (active) setDigestHex(hex);
    }).catch(() => {});
    return () => { active = false; };
  }, [summary.canonicalPayload]);

  return (
    <section id="how-it-works" className="pg-container space-y-5">
      <header className="pg-section-heading">
        <h2 className="pg-headline-lg">From repository to audit log</h2>
        <p className="pg-body-md pg-muted">Follow a workflow through parsing, rule evaluation, risk scoring, and evidence recording.</p>
      </header>
      <HowItWorksIso summary={summary} digestHex={digestHex} />
    </section>
  );
}
