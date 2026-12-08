import React, { useEffect, useMemo, useState } from "react";
import { Route } from "lucide-react";
import { Button, Panel } from "../../../ui";
import {
  ARCH_GATES,
  getArchNode,
  getConnectedNodeAndEdgeSet,
  getGateForNode,
  getTraceSets,
  type GateStageSpec,
} from "../../../iso/architecture/graph";
import { ArchitectureIso } from "../../../iso/architecture/ArchitectureIso";

type ViewMode = "isometric" | "flat";

export function ArchitectureSection() {
  const [viewMode, setViewMode] = useState<ViewMode>(() => {
    if (typeof window !== "undefined" && window.location.hash === "#architecture-flat") {
      return "flat";
    }
    return "isometric";
  });
  const [selectedGateId, setSelectedGateId] = useState<GateStageSpec["id"] | null>(null);
  const [activeNodeId, setActiveNodeId] = useState<string | null>(null);
  const [tracingFinding, setTracingFinding] = useState(false);

  useEffect(() => {
    const syncHash = () => {
      if (window.location.hash === "#architecture-flat") setViewMode("flat");
      else if (window.location.hash === "#architecture") setViewMode("isometric");
    };
    window.addEventListener("hashchange", syncHash);
    return () => window.removeEventListener("hashchange", syncHash);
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
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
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

  return (
    <section id="architecture" className="pg-container space-y-5">
      <div className="flex flex-wrap justify-between items-end gap-4">
        <header className="pg-section-heading">
          <h2 className="pg-headline-lg">How detection connects to triage</h2>
          <p className="pg-body-md pg-muted">Follow a finding from incoming workflow data to a recorded decision.</p>
        </header>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="compact" aria-pressed={tracingFinding} onClick={() => setTracingFinding((value) => !value)}>
            <Route size={16} strokeWidth={1.5} aria-hidden="true" />{tracingFinding ? "Clear trace" : "Trace a finding"}
          </Button>
          <div role="group" aria-label="Architecture view mode" className="pg-segmented">
            <button type="button" aria-pressed={viewMode === "isometric"} onClick={() => switchView("isometric")}>Isometric</button>
            <button type="button" aria-pressed={viewMode === "flat"} onClick={() => switchView("flat")}>Flat</button>
          </div>
        </div>
      </div>
      {viewMode === "flat" ? flatGatesView : (
        <>
          <ArchitectureIso tracingFinding={tracingFinding} onSelectGate={handleSelectGate} />
          {activeGate && (
            <Panel padding="md">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <h3 className="pg-headline-sm">{activeGate.title}</h3>
                <Button variant="ghost" size="compact" onClick={() => handleSelectGate(null)}>Close stage details</Button>
              </div>
              <ul className="list-none grid gap-3 sm:grid-cols-2 mt-2">
                {activeGateNodes.map((node) => node && (
                  <li key={node.id}>
                    <p className="pg-label-md">{node.label}</p>
                    <p className="pg-body-sm pg-muted">{node.role}</p>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </>
      )}
    </section>
  );
}
