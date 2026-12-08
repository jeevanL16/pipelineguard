import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileCode2, RotateCcw, ShieldCheck } from "lucide-react";
import { analyzeWorkflowText } from "../../../rules/analyzer";
import { HERO_BROKEN_WORKFLOW, HERO_FIXED_WORKFLOW } from "../../../rules/sampleWorkflows";
import { SEVERITY_META } from "../../../rules/severity";
import { MOTION, prefersReducedMotion } from "../../../motion/motion";
import { useMotionInView } from "../../../motion/useMotionInView";
import { Badge } from "../../../ui/Badge";
import { Button } from "../../../ui/Button";
import { CodePanel, Panel, type CodeLineAnnotation } from "../../../ui/Panel";
import { Seal } from "../../../ui/Seal";

const PAGE_SIZE = 3;

export function HeroScanDemo() {
  const baseline = useMemo(() => analyzeWorkflowText(HERO_BROKEN_WORKFLOW, "ci.yml"), []);
  const fixed = useMemo(() => analyzeWorkflowText(HERO_FIXED_WORKFLOW, "ci.yml"), []);
  const [patched, setPatched] = useState(false);
  const [running, setRunning] = useState(false);
  const [scanLine, setScanLine] = useState(0);
  const [view, setView] = useState<"findings" | "yaml">("findings");
  const [page, setPage] = useState(0);
  const [focusedLine, setFocusedLine] = useState<number | null>(null);
  const [digest, setDigest] = useState<string | null>(null);
  const region = useRef<HTMLElement>(null);
  const codeRegion = useRef<HTMLDivElement>(null);
  const canAnimate = useMotionInView(region);
  const initialScanPlayed = useRef(false);
  const code = patched ? HERO_FIXED_WORKFLOW : HERO_BROKEN_WORKFLOW;
  const analysis = patched ? fixed : baseline;
  const lineCount = analysis.lineCount;
  const findings = useMemo(() => [...analysis.findings].sort(
    (a, b) => SEVERITY_META[a.severity].order - SEVERITY_META[b.severity].order
  ), [analysis.findings]);
  const annotations = useMemo(() => {
    const entries: Record<number, CodeLineAnnotation> = {};
    for (const result of findings) {
      for (const line of result.relatedLines) entries[line] ??= { severity: result.severity };
    }
    return entries;
  }, [findings]);

  useEffect(() => {
    if (canAnimate && !initialScanPlayed.current) {
      initialScanPlayed.current = true;
      setRunning(true);
    }
  }, [canAnimate]);

  useEffect(() => {
    if (!running || !canAnimate) return;
    const timer = window.setTimeout(() => {
      if (scanLine >= lineCount) {
        setRunning(false);
        setScanLine(0);
      } else {
        setScanLine(scanLine + 1);
      }
    }, MOTION.scanLineMs);
    return () => window.clearTimeout(timer);
  }, [running, canAnimate, lineCount, scanLine]);

  useEffect(() => {
    if (!patched || fixed.findings.length || !crypto.subtle) return;
    let active = true;
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(HERO_FIXED_WORKFLOW)).then((value) => {
      if (active) setDigest(Array.from(new Uint8Array(value), (byte) => byte.toString(16).padStart(2, "0")).join(""));
    }).catch(() => {});
    return () => { active = false; };
  }, [patched, fixed.findings.length]);

  useEffect(() => {
    if (view !== "yaml" || focusedLine === null) return;
    const line = codeRegion.current?.querySelector<HTMLElement>(`[data-line="${focusedLine}"]`);
    line?.focus({ preventScroll: true });
    line?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [view, focusedLine]);

  const runSample = (withFix: boolean) => {
    setPatched(withFix);
    setPage(0);
    setFocusedLine(null);
    setScanLine(0);
    setRunning(!prefersReducedMotion() && canAnimate);
    setView(withFix ? view : "findings");
    if (!withFix) setDigest(null);
  };

  const busy = running && canAnimate;
  const pageCount = Math.max(1, Math.ceil(findings.length / PAGE_SIZE));

  return (
    <section ref={region} className="pg-hero-visual" aria-label="Sample workflow scan">
      <Panel padding="none" tone="raised">
        <header className="pg-hero-visual-header">
          <span className="pg-visual-icon"><FileCode2 size={20} strokeWidth={1.5} aria-hidden="true" /></span>
          <div className="min-w-0">
            <p className="pg-label-sm pg-muted">Sample workflow scan</p>
            <p className="pg-code-sm truncate">.github/workflows/ci.yml</p>
          </div>
          <Badge severity={patched ? "PASS" : baseline.risk.score >= 70 ? "HIGH" : "LOW"}
            label={patched ? "Rechecked" : "Review required"} />
        </header>
        <div className="pg-hero-score">
          <div><span className="pg-label-sm pg-muted">Risk score</span><div data-risk-score>
            <strong>{analysis.risk.score}</strong><span> / 100</span>
          </div></div>
          <div className="pg-hero-result" aria-live="polite">
            {busy ? "Scanning YAML" : `${findings.length} ${findings.length === 1 ? "finding" : "findings"}`}
          </div>
        </div>
        <progress className="pg-scan-progress" aria-label="Workflow scan progress" max={lineCount} value={busy ? scanLine : lineCount} />

        <div className="pg-hero-detail">
          <div className="pg-segmented" role="group" aria-label="Sample view">
            <button type="button" aria-pressed={view === "findings"} onClick={() => setView("findings")}>Findings</button>
            <button type="button" aria-pressed={view === "yaml"} onClick={() => setView("yaml")}>Workflow</button>
          </div>
          {view === "yaml" ? (
            <div ref={codeRegion} className="min-w-0">
              <CodePanel title="ci.yml" code={code} forceDark lineAnnotations={annotations}
                focusedLine={focusedLine} activeScanLine={busy ? scanLine : null} onLineSelect={setFocusedLine} />
            </div>
          ) : findings.length > 0 ? (
            <ul className="pg-hero-findings">
              {findings.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map((finding) => (
                <li key={finding.id}>
                  <button type="button" onClick={() => {
                    setFocusedLine(finding.line ?? null);
                    setView("yaml");
                  }}>
                    <span><Badge severity={finding.severity} /><span className="pg-code-sm pg-muted">{finding.ruleId}</span></span>
                    <span>{finding.title}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <div className="pg-hero-verified">
              <ShieldCheck size={20} strokeWidth={1.5} aria-hidden="true" />
              <div><strong>Sample workflow passed</strong><p className="pg-body-sm pg-muted">The updated YAML cleared the workflow checks.</p></div>
              {digest && <Seal digest={digest} />}
            </div>
          )}
        </div>
        <footer className="pg-hero-visual-footer">
          <div>
            {patched ? (
              <Button variant="secondary" size="compact" onClick={() => runSample(false)}>
                <RotateCcw size={16} strokeWidth={1.5} aria-hidden="true" /> Run scan again
              </Button>
            ) : <Button variant="secondary" size="compact" onClick={() => runSample(true)}>Show fix</Button>}
            {busy && <Button variant="ghost" size="compact" onClick={() => setRunning(false)}>Pause scan</Button>}
          </div>
          {view === "findings" && pageCount > 1 && (
            <div className="pg-pager">
              <Button variant="ghost" size="compact" disabled={page === 0} aria-label="Previous sample findings" onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></Button>
              <span className="pg-code-sm" aria-label="Findings page">{page + 1}/{pageCount}</span>
              <Button variant="ghost" size="compact" disabled={page >= pageCount - 1} aria-label="Next sample findings" onClick={() => setPage(page + 1)}><ChevronRight size={16} /></Button>
            </div>
          )}
        </footer>
      </Panel>
    </section>
  );
}
