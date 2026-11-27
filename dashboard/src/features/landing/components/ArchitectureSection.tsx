import React, { useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw, Route, X } from "lucide-react";
import { Button, Panel } from "../../../ui";
import {
  ARCH_GATES,
  ARCH_NODES,
  getArchNode,
  getConnectedNodeAndEdgeSet,
  getGateForNode,
  getTraceSets,
  type GateStageSpec,
} from "../../../iso/architecture/graph";
import { ArchitectureIso } from "../../../iso/architecture/ArchitectureIso";

type ViewMode = "isometric" | "flat";

export function ArchitectureSection() {
  const sectionRef = useRef<HTMLElement>(null);
  const [inView, setInView] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>(() => {
    if (typeof window !== "undefined" && window.location.hash === "#architecture-flat") {
      return "flat";
    }
    return "isometric";
  });
  const [selectedGateId, setSelectedGateId] = useState<GateStageSpec["id"] | null>(null);
  const [activeNodeId, setActiveNodeId] = useState<string | null>(null);
  const [tracingFinding, setTracingFinding] = useState(false);
  const [replayNonce, setReplayNonce] = useState(0);

  useEffect(() => {
    const syncHash = () => {
      if (window.location.hash === "#architecture-flat") setViewMode("flat");
      else if (window.location.hash === "#architecture") setViewMode("isometric");
    };
    window.addEventListener("hashchange", syncHash);
    return () => window.removeEventListener("hashchange", syncHash);
  }, []);

  useEffect(() => {
    const el = sectionRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const obs = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) setInView(true);
      },
      { threshold: 0.2 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  const switchView = (next: ViewMode) => {
    setViewMode(next);
    if (typeof window !== "undefined") {
      const nextHash = next === "flat" ? "#architecture-flat" : "#architecture";
      window.history.replaceState(null, "", nextHash);
    }
  };

  const handleSelectGate = (id: GateStageSpec["id"] | null) => {
    setSelectedGateId(id);
    setActiveNodeId(null);
  };

  const handleSelectNode = (nodeId: string | null) => {
    setActiveNodeId(nodeId);
    const parentGate = getGateForNode(nodeId);
    setSelectedGateId(parentGate?.id ?? null);
  };

  const activeGate = selectedGateId
    ? ARCH_GATES.find((g) => g.id === selectedGateId) ?? null
    : null;
  const activeGateNodes = useMemo(
    () => (activeGate ? activeGate.nodeIds.map((nid) => getArchNode(nid)).filter(Boolean) : []),
    [activeGate]
  );
  const activeNode = activeNodeId ? getArchNode(activeNodeId) ?? null : null;
  const connected = useMemo(() => getConnectedNodeAndEdgeSet(activeNodeId), [activeNodeId]);
  const traceSets = useMemo(() => getTraceSets(), []);

  const flatGatesView = (
    <Panel padding="md" className="space-y-4">
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-3">
        {ARCH_GATES.map((gate) => {
          const isGateSelected = selectedGateId === gate.id;
          return (
            <div
              key={`flat-${gate.id}`}
              className={`rounded-[8px] border p-3 space-y-2 ${
                isGateSelected
                  ? "border-[var(--pg-primary)] bg-[var(--pg-raised)]"
                  : "border-[var(--pg-line)] bg-[var(--pg-canvas)]"
              }`}
            >
              <div>
                <div className="pg-label-md font-semibold text-[var(--pg-text)]">{gate.title}</div>
                <div className="pg-body-sm text-[var(--pg-text-muted)]">
                  {gate.line1()} {gate.line2()}
                </div>
              </div>
              <div className="space-y-1.5 pt-1 border-t border-[var(--pg-line)]">
                {gate.nodeIds.map((nid) => {
                  const node = getArchNode(nid);
                  if (!node) return null;
                  const isFocused = activeNodeId === node.id;
                  const isNeighbor = connected.nodeIds.has(node.id);
                  const isTrace = tracingFinding && traceSets.nodeIds.has(node.id);
                  const countVal = node.count?.();
                  return (
                    <button
                      key={`flat-node-${node.id}`}
                      type="button"
                      aria-pressed={isFocused}
                      onClick={() => handleSelectNode(isFocused ? null : node.id)}
                      className={`w-full text-left px-2.5 py-2 rounded-[4px] border pg-body-sm cursor-pointer transition-colors ${
                        isFocused || isNeighbor
                          ? "border-[var(--pg-primary)] bg-[var(--pg-raised)] text-[var(--pg-text)]"
                          : isTrace
                          ? "border-[var(--pg-critical)] bg-[var(--pg-critical-tint)] text-[var(--pg-text)]"
                          : "border-[var(--pg-line)] bg-[var(--pg-panel)] text-[var(--pg-text)] hover:border-[var(--pg-line-strong)]"
                      }`}
                    >
                      <div className="font-medium">{node.label}</div>
                      {typeof countVal === "number" && (
                        <div className="pg-code-sm text-[var(--pg-primary)] mt-0.5">{countVal}</div>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      {activeNode && (
        <div className="px-3 py-2.5 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-panel)] pg-body-sm">
          <span className="pg-label-md text-[var(--pg-primary)]">{activeNode.label}:</span>{" "}
          <span className="text-[var(--pg-text)]">{activeNode.role}</span>
        </div>
      )}
    </Panel>
  );

  const controlsBar = (showIsometricControls: boolean) => (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        variant={tracingFinding ? "primary" : "secondary"}
        size="compact"
        aria-pressed={tracingFinding}
        onClick={() => setTracingFinding((v) => !v)}
      >
        <Route size={14} strokeWidth={1.5} />
        {tracingFinding ? "Clear trace" : "Trace a finding"}
      </Button>

      {showIsometricControls && viewMode === "isometric" && (
        <Button
          variant="ghost"
          size="compact"
          onClick={() => setReplayNonce((n) => n + 1)}
        >
          <RotateCcw size={14} strokeWidth={1.5} />
          Show flow again
        </Button>
      )}

      {showIsometricControls && (
        <div
          role="group"
          aria-label="Architecture view mode"
          className="inline-flex items-center rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-panel)] p-0.5"
        >
          {(["isometric", "flat"] as const).map((vm) => (
            <button
              key={vm}
              type="button"
              aria-pressed={viewMode === vm}
              onClick={() => switchView(vm)}
              className={`h-7 px-2.5 rounded-[4px] pg-label-sm capitalize cursor-pointer transition-colors duration-120 ${
                viewMode === vm
                  ? "bg-[var(--pg-raised)] text-[var(--pg-text)]"
                  : "text-[var(--pg-text-muted)] hover:text-[var(--pg-text)]"
              }`}
            >
              {vm}
            </button>
          ))}
        </div>
      )}
    </div>
  );

  const packetLegend = (
    <div className="p-3 rounded-[8px] border border-[var(--pg-line-strong)] bg-[var(--pg-panel)] space-y-2 text-left">
      <div className="pg-label-sm font-semibold text-[var(--pg-text)]">Packets</div>
      <div className="flex items-center gap-2 pg-body-sm text-[var(--pg-text-muted)]">
        <span
          aria-hidden="true"
          className="inline-block w-3 h-3 rounded-[2px] border border-[var(--pg-line-strong)] bg-[var(--pg-iso-packet-top)] shrink-0"
        />
        <span>Workflow document</span>
      </div>
      <div className="flex items-center gap-2 pg-body-sm text-[var(--pg-text-muted)]">
        <span className="inline-flex items-center gap-1 shrink-0" aria-hidden="true">
          <svg width="10" height="10" viewBox="0 0 10 10">
            <polygon points="5,1 9,5 5,9 1,5" fill="var(--pg-critical)" />
          </svg>
          <svg width="10" height="10" viewBox="0 0 10 10">
            <polygon points="5,1 9,9 1,9" fill="var(--pg-high)" />
          </svg>
          <svg width="10" height="10" viewBox="0 0 10 10">
            <rect x="2" y="2" width="6" height="6" fill="var(--pg-medium)" />
          </svg>
        </span>
        <span>Finding by severity</span>
      </div>
      <div className="flex items-center gap-2 pg-body-sm text-[var(--pg-text-muted)]">
        <span
          aria-hidden="true"
          className="inline-block w-3 h-3 rounded-[2px] border border-[var(--pg-line-strong)] bg-[var(--pg-primary)] shrink-0"
        />
        <span>Recorded &amp; verified</span>
      </div>
    </div>
  );

  return (
    <section
      ref={sectionRef}
      id="architecture"
      className="max-w-[1200px] mx-auto px-4 sm:px-6 space-y-5 scroll-mt-20"
    >
      <span id="architecture-flat" className="sr-only" aria-hidden="true" />

      {/* Below 1024px: plain 6-gate Flat list with header & controls above */}
      <div className="lg:hidden space-y-5">
        <div className="space-y-3">
          <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
            How detection connects to triage
          </h2>
          <p className="pg-body-md text-[var(--pg-text-muted)] m-0 max-w-[40rem]">
            Six deterministic gates route repositories, YAML workflows, secrets, and build artifacts into scored findings and enforced gates.
          </p>
          {controlsBar(false)}
        </div>
        {flatGatesView}
      </div>

      {/* >= 1024px: Flat view fallback when selected via toggle/#architecture-flat */}
      {viewMode === "flat" ? (
        <div className="hidden lg:block space-y-5">
          <div className="flex items-end justify-between gap-4">
            <div className="space-y-2 max-w-[40rem]">
              <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
                How detection connects to triage
              </h2>
              <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
                Six deterministic gates route repositories, YAML workflows, secrets, and build artifacts into scored findings and enforced gates.
              </p>
            </div>
            {controlsBar(true)}
          </div>
          {flatGatesView}
        </div>
      ) : (
        /* >= 1024px Isometric view: heading/lead/controls in empty bottom-left triangle, legend top-right */
        <Panel
          padding="none"
          className="hidden lg:block relative border border-[var(--pg-line)] bg-[var(--pg-canvas)] overflow-hidden"
        >
          <ArchitectureIso
            selectedGateId={selectedGateId}
            onSelectGate={handleSelectGate}
            tracingFinding={tracingFinding}
            replayNonce={replayNonce}
            inView={inView}
          />

          {/* Top-right empty triangle: packet legend */}
          <div className="absolute top-4 right-4 z-10 max-w-[230px]">
            {packetLegend}
          </div>

          {/* Bottom-left empty triangle: heading, lead copy, controls & active gate node popover */}
          <div className="absolute bottom-4 left-4 z-10 max-w-[395px] xl:max-w-[475px] space-y-2.5">
            {activeGate && (
              <div
                role="region"
                aria-label={`${activeGate.title} stage nodes`}
                className="p-3 rounded-[8px] border border-[var(--pg-line-strong)] bg-[var(--pg-panel)] space-y-2 shadow-[var(--pg-overlay-shadow)]"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="pg-label-md font-semibold text-[var(--pg-text)]">
                    {activeGate.title} stage ({activeGateNodes.length})
                  </span>
                  <button
                    type="button"
                    aria-label="Close stage details"
                    onClick={() => handleSelectGate(null)}
                    className="p-0.5 rounded-[4px] text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] cursor-pointer"
                  >
                    <X size={14} strokeWidth={1.5} />
                  </button>
                </div>
                <ul className="m-0 p-0 list-none space-y-1">
                  {activeGateNodes.map((n) => {
                    if (!n) return null;
                    const cnt = n.count?.();
                    return (
                      <li key={`pop-${n.id}`} className="pg-body-sm text-[var(--pg-text-muted)]">
                        <span className="font-medium text-[var(--pg-text)]">{n.label}</span>
                        {typeof cnt === "number" ? (
                          <span className="pg-code-sm text-[var(--pg-primary)] ml-1.5">{cnt}</span>
                        ) : null}
                        <span> — {n.role}</span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}

            <div className="space-y-1">
              <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
                How detection connects to triage
              </h2>
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
                Six gates route workflows, secrets, and build digests to audit triage.
              </p>
            </div>
            {controlsBar(true)}
          </div>
        </Panel>
      )}

      {/* Hidden semantic list mirroring graph.ts cleanly for screen readers & tests */}
      <ul aria-label="Architecture pipeline stages" className="sr-only">
        {ARCH_NODES.map((node) => {
          const countVal = node.count?.();
          return (
            <li key={`sr-${node.id}`}>
              <button
                type="button"
                onFocus={() => handleSelectNode(node.id)}
                onBlur={() => handleSelectNode(null)}
                onClick={() => handleSelectNode(activeNodeId === node.id ? null : node.id)}
              >
                Gate {getGateForNode(node.id)?.title ?? node.layer}: {node.label}
                {typeof countVal === "number" ? ` (${countVal})` : ""} — {node.role}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
