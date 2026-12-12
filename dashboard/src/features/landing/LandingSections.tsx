import React, { useEffect } from "react";
import { Button } from "../../ui/Button";
import { useLocation } from "react-router-dom";
import { IncidentTabsSection } from "./components/IncidentTabsSection";
import { PlaygroundSection } from "./components/PlaygroundSection";
import { HowItWorksSection } from "./components/HowItWorksSection";
import { ArchitectureSection } from "./components/ArchitectureSection";
import { RulesCatalogSection } from "./components/RulesCatalogSection";
import { DashboardPreviewSection } from "./components/DashboardPreviewSection";
import { FaqSection } from "./components/FaqSection";

export function LandingSections({ onOpenConnect, onReady }: {
  onOpenConnect: (element: HTMLElement) => void;
  onReady: (ready: true) => void;
}) {
  const { hash } = useLocation();
  useEffect(() => onReady(true), [onReady]);
  useEffect(() => {
    if (!hash || hash === "#top") return;
    document.getElementById(hash === "#architecture-flat" ? "architecture" : hash.slice(1))?.scrollIntoView();
  }, [hash]);

  return <>
    <div className="pg-landing-band pg-reveal" data-motion-scope><PlaygroundSection /></div>
    <div className="pg-landing-band pg-reveal" data-motion-scope><IncidentTabsSection /></div>
    <div className="pg-landing-band pg-reveal" data-motion-scope><HowItWorksSection /></div>
    <div className="pg-landing-band pg-reveal" data-motion-scope><ArchitectureSection /></div>
    <div className="pg-landing-band pg-reveal" data-motion-scope><RulesCatalogSection /></div>
    <div className="pg-landing-band pg-reveal" data-motion-scope><DashboardPreviewSection /></div>
    <div className="pg-landing-band pg-reveal" data-motion-scope><FaqSection /></div>
    <section className="pg-container pg-section" aria-labelledby="connect-title">
      <div className="pg-panel pg-connect-cta">
        <div>
          <h2 className="pg-headline-lg" id="connect-title">Inspect a repository</h2>
          <p className="pg-body-md pg-muted">Register a GitHub repository to track its workflows and review findings in the console.</p>
        </div>
        <Button onClick={(event) => onOpenConnect(event.currentTarget)}>Connect repository</Button>
      </div>
    </section>
  </>;
}
