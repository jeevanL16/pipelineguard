import React, { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { IncidentTabsSection } from "./components/IncidentTabsSection";
import { PlaygroundSection } from "./components/PlaygroundSection";
import { HowItWorksSection } from "./components/HowItWorksSection";
import { ArchitectureSection } from "./components/ArchitectureSection";
import { RulesCatalogSection } from "./components/RulesCatalogSection";
import { DashboardPreviewSection } from "./components/DashboardPreviewSection";
import { FaqSection } from "./components/FaqSection";

export function LandingSections() {
  const { hash } = useLocation();
  useEffect(() => {
    if (!hash || hash === "#top") return;
    document.getElementById(hash === "#architecture-flat" ? "architecture" : hash.slice(1))?.scrollIntoView();
  }, [hash]);

  useEffect(() => {
    if (!("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.setAttribute("data-revealed", "true");
        observer.unobserve(entry.target);
      }
    }, { threshold: .22 });
    for (const node of document.querySelectorAll(".pg-landing-band > section")) observer.observe(node);
    return () => observer.disconnect();
  }, []);

  return <>
    <div className="pg-landing-band"><PlaygroundSection /></div>
    <div className="pg-landing-band"><IncidentTabsSection /></div>
    <div className="pg-landing-band"><HowItWorksSection /></div>
    <div className="pg-landing-band"><ArchitectureSection /></div>
    <div className="pg-landing-band"><RulesCatalogSection /></div>
    <div className="pg-landing-band"><DashboardPreviewSection /></div>
    <div className="pg-landing-band"><FaqSection /></div>
  </>;
}
