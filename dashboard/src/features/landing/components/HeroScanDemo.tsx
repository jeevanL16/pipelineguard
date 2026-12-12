import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileCode2, RotateCcw, ShieldCheck } from "lucide-react";
import { sampleReport } from "../../../generated/sampleData";
import { Badge } from "../../../ui/Badge";
import { Button } from "../../../ui/Button";
import { CodePanel, Panel, type CodeLineAnnotation } from "../../../ui/Panel";
import { Seal } from "../../../ui/Seal";

const PAGE_SIZE = 3;

export function HeroScanDemo({ onReady }: { onReady: (ready: true) => void }) {
  const [patched, setPatched] = useState(false);
  const [view, setView] = useState<"findings" | "yaml">("findings");
  const [page, setPage] = useState(0);
  const [focusedLine, setFocusedLine] = useState<number | null>(null);
  const codeRegion = useRef<HTMLDivElement>(null);
  const scan = patched ? sampleReport.after : sampleReport.before;
  const { findings } = scan;
  const annotations = useMemo(() => {
    const entries: Record<number, CodeLineAnnotation> = {};
    for (const result of findings) {
      if (result.sourceLine !== null) entries[result.sourceLine] ??= { severity: result.severity };
    }
    return entries;
  }, [findings]);

  useEffect(() => onReady(true), [onReady]);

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
    setView(withFix ? view : "findings");
  };

  const pageCount = Math.max(1, Math.ceil(findings.length / PAGE_SIZE));

  return (
    <section id="sample-output" className="pg-hero-visual scroll-mt-20" aria-label="Sample scan">
      <Panel padding="none" tone="raised">
        <header className="pg-hero-visual-header">
          <span className="pg-visual-icon"><FileCode2 size={20} strokeWidth={1.5} aria-hidden="true" /></span>
          <div className="min-w-0">
            <p className="pg-label-sm pg-muted">Sample scan</p>
            <p className="pg-code-sm truncate">{scan.path}</p>
          </div>
          <Badge severity={scan.gate === "BLOCK" ? "CRITICAL" : "PASS"}
            label={scan.gate} />
        </header>
        <div className="pg-hero-score">
          <div><span className="pg-label-sm pg-muted">Risk score</span><div data-risk-score>
            <strong>{scan.score}</strong><span> / 100</span>
          </div></div>
          <div className="pg-hero-result" aria-live="polite">
            {findings.length} {findings.length === 1 ? "finding" : "findings"} · Gate {sampleReport.threshold}
          </div>
        </div>

        <div className="pg-hero-detail">
          <div className="pg-segmented" role="group" aria-label="Sample view">
            <button type="button" aria-pressed={view === "findings"} onClick={() => setView("findings")}>Findings</button>
            <button type="button" aria-pressed={view === "yaml"} onClick={() => setView("yaml")}>Workflow</button>
          </div>
          {view === "yaml" ? (
            <div ref={codeRegion} className="min-w-0">
              <CodePanel title={scan.path} code={scan.code} wrap lineAnnotations={annotations}
                focusedLine={focusedLine} onLineSelect={setFocusedLine} />
            </div>
          ) : findings.length > 0 ? (
            <ul key={`${patched}:${page}`} className="pg-hero-findings pg-stagger" data-motion-scope>
              {findings.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map((finding, order) => (
                <li key={finding.fingerprint} style={{ "--pg-order": order } as React.CSSProperties}>
                  <button type="button" onClick={() => {
                    setFocusedLine(finding.sourceLine);
                    setView("yaml");
                  }}>
                    <span><Badge severity={finding.severity} /><span className="pg-code-sm pg-muted">{finding.rule_id}</span>{finding.sourceLine != null && <span className="pg-code-sm pg-muted">{finding.file}:{finding.sourceLine}</span>}</span>
                    <span>{finding.title}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <div className="pg-hero-verified">
              <ShieldCheck size={20} strokeWidth={1.5} aria-hidden="true" />
              <div><strong>Sample workflow passed</strong><p className="pg-body-sm pg-muted">The updated YAML cleared the workflow checks.</p></div>
              <Seal digest={scan.workflowDigest} />
            </div>
          )}
        </div>
        <footer className="pg-hero-visual-footer">
          <div>
            {patched ? (
              <Button variant="secondary" size="compact" onClick={() => runSample(false)}>
                <RotateCcw size={16} strokeWidth={1.5} aria-hidden="true" /> View original scan
              </Button>
            ) : <Button variant="secondary" size="compact" onClick={() => runSample(true)}>View fixed scan</Button>}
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
