import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { BrandWordmark, Button, Panel, Skeleton, useToast } from "../../ui";
import { buttonClasses } from "../../ui/Button";
import { GateRadar } from "../../iso/GateRadar";
import { prefersReducedMotion } from "../../motion/motion";
import { LandingNav } from "./components/LandingNav";
import { HeroScanDemo } from "./components/HeroScanDemo";
import { IncidentTabsSection } from "./components/IncidentTabsSection";
import { PlaygroundSection } from "./components/PlaygroundSection";
import { HowItWorksSection } from "./components/HowItWorksSection";
import { ArchitectureSection } from "./components/ArchitectureSection";
import { RulesCatalogSection } from "./components/RulesCatalogSection";
import { DashboardPreviewSection } from "./components/DashboardPreviewSection";
import { FaqSection } from "./components/FaqSection";

const ConnectRepositoryForm = lazy(() => import("../pipelines/components/ConnectRepositoryForm")
  .then((module) => ({ default: module.ConnectRepositoryForm })));
const ConnectRepositoryDialog = lazy(() => import("../pipelines/components/ConnectRepositoryDialog")
  .then((module) => ({ default: module.ConnectRepositoryDialog })));

export function LandingPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { pushToast } = useToast();
  const [connectOpen, setConnectOpen] = useState(false);
  const [connectOpener, setConnectOpener] = useState<HTMLElement | null>(null);
  const [loadFooterForm, setLoadFooterForm] = useState(false);
  const footerFormRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const target = footerFormRef.current;
    if (!target || typeof IntersectionObserver === "undefined") {
      setLoadFooterForm(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setLoadFooterForm(true);
        observer.disconnect();
      }
    }, { rootMargin: "240px" });
    observer.observe(target);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!location.hash) return;
    const id = location.hash.slice(1);
    const el = document.getElementById(id);
    if (el) {
      requestAnimationFrame(() => {
        el.scrollIntoView({
          behavior: prefersReducedMotion() ? "auto" : "smooth",
          block: "start",
        });
      });
    }
  }, [location.hash]);

  const openDialog = (opener?: HTMLElement | null) => {
    setConnectOpener(opener ?? null);
    setConnectOpen(true);
  };

  return (
    <div id="top" className="pg-landing min-h-screen text-[var(--pg-text)]">
      <a className="pg-skip-link" href="#landing-content">Skip to content</a>
      <LandingNav onOpenConnect={openDialog} />

      <main id="landing-content" tabIndex={-1} className="space-y-16 sm:space-y-24 pb-20">
        {/* Hero */}
        <section className="pg-hero">
          <div className="pg-hero-intro space-y-4">
            <p className="pg-kicker pg-terminal-label">CI/CD security</p>
            <h1 className="pg-display-xl text-[var(--pg-text)] m-0">
              Catch risky workflow changes <span>before they run.</span>
            </h1>
            <p className="pg-body-lg text-[var(--pg-text-muted)] max-w-[40rem] m-0">
              PipelineGuard reads your GitHub Actions workflows, flags unpinned actions, exposed secrets and unverified artifacts, and records every decision in an audit log.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button
                variant="primary"
                onClick={(e) => openDialog(e.currentTarget)}
              >
                Connect repository
              </Button>
              <a href="#playground" className={buttonClasses("secondary")}>Scan a workflow here</a>
            </div>
          </div>

          <GateRadar />
          <HeroScanDemo />

          <p className="pg-body-sm text-[var(--pg-text-muted)] max-w-[40rem] m-0 pt-3 border-t border-[var(--pg-line)]">
            Twenty-three workflow rules, secret-signature patterns and SHA-256 artifact verification run on every push.
          </p>
        </section>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <IncidentTabsSection />
        </div>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <PlaygroundSection />
        </div>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <HowItWorksSection />
        </div>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <ArchitectureSection />
        </div>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <RulesCatalogSection />
        </div>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <DashboardPreviewSection />
        </div>

        <div className="border-t border-[var(--pg-line)]/60 pt-16 sm:pt-20">
          <FaqSection />
        </div>

        {/* Final Call to Action (centered panel per DESIGN.md layout) */}
        <section ref={footerFormRef} className="max-w-[1200px] mx-auto px-4 sm:px-6 pt-8">
          <div className="max-w-[540px] mx-auto space-y-4">
            <div className="text-center space-y-2">
              <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
                Connect a repository
              </h2>
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
                Inspect workflow triggers before committing changes or open the full operational console.
              </p>
            </div>

            <Panel>
              <Suspense fallback={<Skeleton height="6rem" />}>
                {loadFooterForm ? (
                  <ConnectRepositoryForm
                    compactIntro
                    onSuccess={(createdId) => {
                      pushToast({ message: `Repository connected (${createdId}). First scan queued.`, tone: "pass" });
                      navigate("/app/pipelines");
                    }}
                  />
                ) : <Skeleton height="6rem" />}
              </Suspense>
            </Panel>

            <div className="text-center">
              <NavLink
                to="/app"
                className="pg-body-sm text-[var(--pg-text-muted)] hover:text-[var(--pg-primary)] underline"
              >
                Open dashboard without connecting a repository
              </NavLink>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-[var(--pg-line)] bg-[var(--pg-panel)]">
        <div className="max-w-[1200px] mx-auto px-4 sm:px-6 py-8 flex flex-col sm:flex-row sm:items-center justify-between gap-6">
          <div className="space-y-1.5">
            <BrandWordmark />
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
              Workflow inspection (PG-WF-001–023), secret leak policies, and SHA-256 verification.
            </p>
          </div>
          <nav aria-label="Footer navigation" className="flex flex-wrap items-center gap-5 pg-body-sm">
            <a href="#rules" className="text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] no-underline">
              Rules
            </a>
            <a href="#playground" className="text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] no-underline">
              Playground
            </a>
            <NavLink to="/app" className="text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] no-underline">
              Dashboard
            </NavLink>
            <a
              href="https://github.com/jeevanL16/pipelineguard"
              target="_blank"
              rel="noreferrer"
              className="text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] no-underline"
            >
              GitHub
            </a>
          </nav>
        </div>
      </footer>

      <Suspense fallback={null}>
        {(connectOpen || connectOpener) && <ConnectRepositoryDialog
          open={connectOpen}
          onOpenChange={setConnectOpen}
          openerEl={connectOpener}
          onConnected={() => navigate("/app/pipelines")}
        />}
      </Suspense>
    </div>
  );
}
