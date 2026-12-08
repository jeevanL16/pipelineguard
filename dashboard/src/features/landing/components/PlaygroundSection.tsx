import React, { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { analyzeWorkflowText } from "../../../rules/analyzer";
import { PLAYGROUND_SAMPLES } from "../../../rules/sampleWorkflows";
import { getSeverityMeta, SEVERITY_META } from "../../../rules/severity";
import { MAX_WORKFLOW_BYTES } from "../../../rules/parser";
import type { AnalysisResult, Severity } from "../../../rules/schemas";
import { Badge, Button, Dialog, Panel, Skeleton } from "../../../ui";
import { useToast } from "../../../ui";

const ConnectRepositoryForm = lazy(() => import("../../pipelines/components/ConnectRepositoryForm")
  .then((module) => ({ default: module.ConnectRepositoryForm })));
const PAGE_SIZE = 3;
const SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"] as const;

export function PlaygroundSection() {
  const { pushToast } = useToast();
  const [yamlText, setYamlText] = useState(PLAYGROUND_SAMPLES[0].yaml);
  const [result, setResult] = useState<AnalysisResult>(() =>
    analyzeWorkflowText(PLAYGROUND_SAMPLES[0].yaml, "playground.yml")
  );
  const [showConnect, setShowConnect] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const [focusedLine, setFocusedLine] = useState<number | null>(null);
  const [findingPage, setFindingPage] = useState(0);

  const workerRef = useRef<Worker | null>(null);
  const jobIdRef = useRef(0);
  const gutterRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    return () => {
      workerRef.current?.terminate();
    };
  }, []);

  // 300ms debounce; offloads workflows >200 lines to Web Worker so typing stays responsive
  useEffect(() => {
    const id = ++jobIdRef.current;
    const timer = window.setTimeout(() => {
      if (!yamlText.trim()) {
        setResult({
          findings: [],
          parseError: null,
          parseErrorLine: null,
          risk: { score: 0, grade: "A" },
          lineCount: 0,
          suppressedCount: 0,
        });
        return;
      }

      const lines = yamlText.split(/\r?\n/).length;
      if ((lines > 200 || yamlText.length > 32_768) && typeof Worker !== "undefined") {
        if (!workerRef.current) {
          workerRef.current = new Worker(
            new URL("../../../rules/scanner.worker.ts", import.meta.url),
            { type: "module" }
          );
        }
        const worker = workerRef.current;
        worker.onmessage = (e: MessageEvent<{ id: number; result: AnalysisResult }>) => {
          if (e.data.id === jobIdRef.current) {
            setResult(e.data.result);
          }
        };
        worker.postMessage({ id, yaml: yamlText, file: "playground.yml" });
      } else {
        setResult(analyzeWorkflowText(yamlText, "playground.yml"));
      }
    }, 300);

    return () => {
      window.clearTimeout(timer);
      jobIdRef.current += 1;
    };
  }, [yamlText]);

  const lineCount = Math.max(1, yamlText.split(/\r?\n/).length);

  const lineSeverityMap = useMemo(() => {
    const map = new Map<number, Severity>();
    if (result.parseErrorLine) {
      map.set(result.parseErrorLine, "CRITICAL");
      return map;
    }
    for (const f of result.findings) {
      const lines = f.relatedLines.length > 0 ? f.relatedLines : f.line ? [f.line] : [];
      for (const ln of lines) {
        const existing = map.get(ln);
        if (!existing || SEVERITY_META[f.severity].order < SEVERITY_META[existing].order) {
          map.set(ln, f.severity);
        }
      }
    }
    return map;
  }, [result]);

  const jumpToLine = (lineNum: number) => {
    const el = textareaRef.current;
    if (!el || lineNum < 1) return;
    const allLines = yamlText.split(/\r?\n/);
    let startIdx = 0;
    for (let i = 0; i < Math.min(lineNum - 1, allLines.length); i++) {
      startIdx += allLines[i].length + 1;
    }
    const endIdx = startIdx + (allLines[lineNum - 1]?.length ?? 0);
    setFocusedLine(lineNum);
    el.focus({ preventScroll: true });
    el.setSelectionRange(startIdx, endIdx);
    const lineHeight = parseFloat(getComputedStyle(el).lineHeight);
    el.scrollTop = Math.max(0, (lineNum - 1) * lineHeight - el.clientHeight / 2);
    if (gutterRef.current) gutterRef.current.scrollTop = el.scrollTop;
    el.scrollIntoView({ block: "nearest" });
  };

  const clearWorkflow = () => {
    setYamlText("");
    setFocusedLine(null);
    setFindingPage(0);
    setConfirmClear(false);
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const pageCount = Math.max(1, Math.ceil(result.findings.length / PAGE_SIZE));
  const page = Math.min(findingPage, pageCount - 1);
  const counts = SEVERITIES.map((severity) => ({
    severity, count: result.findings.filter((item) => item.severity === severity).length,
  })).filter(({ count }) => count > 0);

  return (
    <section id="playground" className="pg-container space-y-6">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div className="max-w-[40rem] space-y-2">
          <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
            Test a workflow before pushing
          </h2>
          <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
            Paste any GitHub Actions YAML. Inspection runs locally in your browser using the shared PipelineGuard rule engine; nothing is uploaded.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {PLAYGROUND_SAMPLES.map((s) => (
            <Button
              key={s.id}
              variant="secondary"
              size="compact"
              onClick={() => {
                setFindingPage(0);
                setFocusedLine(null);
                setYamlText(s.yaml);
              }}
            >
              {s.label}
            </Button>
          ))}
          {yamlText.length > 0 && (
            <Button variant="ghost" size="compact" onClick={() => {
              if (PLAYGROUND_SAMPLES.some((sample) => sample.yaml === yamlText)) clearWorkflow();
              else setConfirmClear(true);
            }}>
              Clear
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* Line-numbered YAML Editor */}
        <div className="lg:col-span-7 pg-panel flex min-w-0 flex-col overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--pg-line)] bg-[var(--pg-panel)] flex items-center justify-between gap-2">
            <label
              htmlFor="playground-yaml-input"
              className="pg-code-sm text-[var(--pg-text-muted)] min-w-0 break-all"
            >
              .github/workflows/playground.yml
            </label>
            <span className="pg-code-sm text-[var(--pg-text-muted)] pg-tnum shrink-0">
              {lineCount} lines
            </span>
          </div>

          <div className="pg-workflow-editor">
            <div
              ref={gutterRef}
              aria-hidden="true"
              className="w-11 py-3 text-right select-none overflow-hidden pg-code-md text-[var(--pg-text-muted)] border-r border-[var(--pg-line)] bg-[var(--pg-panel)]"
            >
              {Array.from({ length: lineCount }, (_, idx) => {
                const ln = idx + 1;
                const sev = lineSeverityMap.get(ln);
                const meta = sev ? getSeverityMeta(sev) : null;
                const isFocused = focusedLine === ln;
                return (
                  <div
                    key={ln}
                    data-active-line={isFocused || undefined}
                    className="pr-2.5 pl-1.5"
                    style={{
                      backgroundColor: isFocused ? "var(--pg-raised)" : meta?.tintVar,
                      color: meta ? meta.fgVar : undefined,
                      borderLeft: `3px solid ${isFocused ? "var(--pg-primary)" : meta?.fgVar ?? "transparent"}`,
                    }}
                  >
                    {ln}
                  </div>
                );
              })}
            </div>

            <textarea
              ref={textareaRef}
              id="playground-yaml-input"
              maxLength={MAX_WORKFLOW_BYTES}
              spellCheck={false}
              wrap="off"
              autoCapitalize="off"
              autoCorrect="off"
              value={yamlText}
              onChange={(e) => {
                setFocusedLine(null);
                setFindingPage(0);
                setYamlText(e.target.value);
              }}
              onScroll={(e) => {
                if (gutterRef.current) {
                  gutterRef.current.scrollTop = e.currentTarget.scrollTop;
                }
              }}
              placeholder="Paste a GitHub Actions workflow to see what PipelineGuard flags."
              className="min-w-0 p-3 bg-transparent text-[var(--pg-text)] pg-code-md resize-none border-none overflow-auto"
            />
          </div>
        </div>

        {/* Results Panel */}
        <Panel className="lg:col-span-5 flex flex-col gap-4 min-w-0">
          <div className="flex items-center justify-between gap-2 pb-3 border-b border-[var(--pg-line)]">
            <h3 className="pg-headline-sm text-[var(--pg-text)] m-0">Findings</h3>
            <span className="pg-data-md text-[var(--pg-text-muted)]">
              {!yamlText.trim()
                ? "Ready"
                : result.parseError
                ? "Syntax error"
                : `Risk ${result.risk.score}/100 · Grade ${result.risk.grade}`}
            </span>
          </div>

          {!yamlText.trim() ? (
            <p className="pg-body-sm text-[var(--pg-text-muted)] py-6 m-0">
              Paste a GitHub Actions workflow to see what PipelineGuard flags.
            </p>
          ) : result.parseError ? (
            <div
              role="alert"
              className="rounded-[8px] border border-[var(--pg-critical)] bg-[var(--pg-critical-tint)] p-3.5 space-y-1"
            >
              <div className="pg-label-md text-[var(--pg-critical)]">YAML parse error</div>
              <p className="pg-body-sm text-[var(--pg-text)] m-0">{result.parseError}</p>
            </div>
          ) : result.findings.length === 0 ? (
            <div className="py-4 space-y-2">
              <Badge severity="PASS" label="No workflow findings" />
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
                All checks passed on {lineCount} lines of YAML.
              </p>
            </div>
          ) : (<>
            <div className="pg-severity-summary">
              <svg className="pg-severity-bar" viewBox={`0 0 ${result.findings.length} 1`} preserveAspectRatio="none" aria-hidden="true">
                {counts.map(({ severity, count }, index) => (
                  <rect key={severity} x={counts.slice(0, index).reduce((total, item) => total + item.count, 0)}
                    width={count} height={1} fill={SEVERITY_META[severity].fgVar} />
                ))}
              </svg>
              <ul aria-label="Findings by severity">
                {counts.map(({ severity, count }) => <li key={severity}><Badge severity={severity} label={`${count} ${SEVERITY_META[severity].label}`} /></li>)}
              </ul>
            </div>
            <ul className="m-0 p-0 list-none space-y-2.5">
              {result.findings.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map((f) => (
                <li key={f.id}>
                  <button
                    type="button"
                    onClick={() => f.line && jumpToLine(f.line)}
                    className="pg-playground-finding cursor-pointer"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge severity={f.severity} />
                        <span className="pg-code-sm text-[var(--pg-text)] font-medium">
                          {f.ruleId}
                        </span>
                      </div>
                      {f.line && (
                        <span className="pg-code-sm text-[var(--pg-text-muted)]">Line {f.line}</span>
                      )}
                    </div>
                    <div className="pg-body-sm text-[var(--pg-text)]">{f.message}</div>
                    <div className="pg-body-sm text-[var(--pg-text-muted)]">
                      Fix: {f.fixSummary}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
            {pageCount > 1 && <div className="pg-pager">
              <Button size="compact" variant="ghost" disabled={page === 0} aria-label="Previous playground findings" onClick={() => setFindingPage(page - 1)}><ChevronLeft size={16} /></Button>
              <span className="pg-code-sm">{page + 1}/{pageCount}</span>
              <Button size="compact" variant="ghost" disabled={page >= pageCount - 1} aria-label="Next playground findings" onClick={() => setFindingPage(page + 1)}><ChevronRight size={16} /></Button>
            </div>}
          </>)}

          <div className="mt-auto pt-3 border-t border-[var(--pg-line)] space-y-3">
            {!showConnect ? (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="pg-body-sm text-[var(--pg-text-muted)]">
                  Want automatic checks on push?
                </span>
                <Button variant="secondary" size="compact" onClick={() => setShowConnect(true)}>
                  Connect repository
                </Button>
              </div>
            ) : (
              <Suspense fallback={<Skeleton height="6rem" />}>
                <ConnectRepositoryForm
                  compactIntro
                  onCancel={() => setShowConnect(false)}
                  onSuccess={() => {
                    setShowConnect(false);
                    pushToast({ message: "Repository connected. First scan queued.", tone: "pass" });
                  }}
                />
              </Suspense>
            )}
          </div>
        </Panel>
      </div>
      <Dialog open={confirmClear} onOpenChange={setConfirmClear} title="Clear workflow?"
        description="This will discard the YAML in the editor.">
        <div className="flex justify-end gap-3">
          <Button variant="secondary" onClick={() => setConfirmClear(false)}>Cancel</Button>
          <Button variant="danger" onClick={clearWorkflow}>Clear workflow</Button>
        </div>
      </Dialog>
    </section>
  );
}
