import React, { Suspense, lazy, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { ArrowDown, ArrowUpRight } from "lucide-react";
import { BrandWordmark } from "../../ui/BrandMark";
import { Button, buttonClasses } from "../../ui/Button";
import { LandingNav } from "./components/LandingNav";

const HeroScanDemo = lazy(() => import("./components/HeroScanDemo")
  .then((module) => ({ default: module.HeroScanDemo })));
const LandingSections = lazy(() => import("./LandingSections")
  .then((module) => ({ default: module.LandingSections })));
const ConnectRepositoryDialog = lazy(() => import("../pipelines/components/ConnectRepositoryDialog")
  .then((module) => ({ default: module.ConnectRepositoryDialog })));

export function LandingPage() {
  const navigate = useNavigate();
  const [sectionsReady, setSectionsReady] = useState(false);
  const [connectOpen, setConnectOpen] = useState(false);
  const [connectOpener, setConnectOpener] = useState<HTMLElement | null>(null);
  const openConnect = (opener?: HTMLElement | null) => {
    setConnectOpener(opener ?? null);
    setConnectOpen(true);
  };

  return (
    <div id="top" className="pg-landing min-h-screen">
      <a className="pg-skip-link" href="#landing-content">Skip to content</a>
      <LandingNav onOpenConnect={openConnect} />
      <main id="landing-content" tabIndex={-1}>
        <section className="pg-container pg-hero" aria-labelledby="hero-title">
          <div className="pg-hero-intro">
            <p className="pg-kicker">GitHub Actions security</p>
            <h1 className="pg-display-xl" id="hero-title">
              Catch risky workflow changes before they run.
            </h1>
            <p className="pg-body-md pg-muted">
              Find unsafe workflow settings, exposed secrets, and unverified artifacts before changes reach production.
            </p>
            <div className="pg-hero-actions">
              <Button onClick={(event) => openConnect(event.currentTarget)}>
                Connect repository <ArrowUpRight size={16} strokeWidth={1.5} aria-hidden="true" />
              </Button>
              <a className={buttonClasses("secondary")} href="#playground">
                Try the playground <ArrowDown size={16} strokeWidth={1.5} aria-hidden="true" />
              </a>
            </div>
            <ul className="pg-hero-facts" aria-label="PipelineGuard features">
              <li><strong>23</strong> workflow rules</li>
              <li><strong>SHA-256</strong> artifact checks</li>
            </ul>
          </div>

          <Suspense fallback={
            <div className="pg-panel pg-hero-visual pg-hero-loading" aria-busy="true">
              <p className="pg-label-md">Sample workflow scan</p>
              <span className="pg-skeleton-bar" />
              <span className="pg-skeleton-bar" />
              <span className="pg-skeleton-bar" />
            </div>
          }>
            <HeroScanDemo />
          </Suspense>
        </section>
        <Suspense fallback={<div className="pg-lower-loading" role="status">Loading workflow examples…</div>}><LandingSections onOpenConnect={openConnect} onReady={setSectionsReady} /></Suspense>
      </main>

      {sectionsReady && <footer className="pg-site-footer">
        <div className="pg-container pg-footer-grid">
          <div className="pg-footer-brand">
            <BrandWordmark />
            <p className="pg-body-sm pg-muted">PipelineGuard v{__PIPELINEGUARD_VERSION__}</p>
          </div>
          <nav aria-label="Product">
            <h2>Product</h2>
            <NavLink to="/app">Dashboard</NavLink>
            <a href="#playground">Playground</a>
          </nav>
          <nav aria-label="Documentation">
            <h2>Docs</h2>
            <a href="#how-it-works">How it works</a>
            <a href="#rules">Workflow rules</a>
          </nav>
          <nav aria-label="Security">
            <h2>Security</h2>
            <a href="/.well-known/security.txt">Security contact</a>
            <a href="#architecture">Architecture</a>
          </nav>
          <nav aria-label="GitHub">
            <h2>GitHub</h2>
            <a href="https://github.com/jeevanL16/pipelineguard" rel="noreferrer" target="_blank">Source code</a>
            <a href="https://github.com/jeevanL16/pipelineguard/issues" rel="noreferrer" target="_blank">Issues</a>
          </nav>
        </div>
      </footer>}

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
