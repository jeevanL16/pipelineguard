import { describe, expect, it } from "vitest";
import { ARCH_EDGES, ARCH_GATES, ARCH_NODES, getArchNode, getTraceSets } from "../graph";
import { WORKFLOW_RULES } from "../../../rules/registry";
import { SECRET_PATTERN_RULES } from "../../../rules/sampleWorkflows";
import { CI_GATE_THRESHOLD } from "../../../rules/analyzer";

describe("Architecture isometric graph & gates integrity", () => {
  it("contains only valid edge endpoints flowing strictly forward across layers", () => {
    for (const edge of ARCH_EDGES) {
      const fromNode = getArchNode(edge.from);
      const toNode = getArchNode(edge.to);
      expect(fromNode, `Missing source node: ${edge.from}`).toBeDefined();
      expect(toNode, `Missing target node: ${edge.to}`).toBeDefined();
      expect(toNode!.layer).toBeGreaterThan(fromNode!.layer);
    }
  });

  it("maintains a continuous trace path from layer 0 to layer 6", () => {
    const traceEdges = ARCH_EDGES.filter((e) => e.trace);
    expect(traceEdges.length).toBeGreaterThanOrEqual(6);

    const { nodeIds } = getTraceSets();
    const layersPresent = new Set<number>();
    nodeIds.forEach((id) => {
      const n = getArchNode(id);
      if (n) layersPresent.add(n.layer);
    });
    expect(layersPresent).toEqual(new Set([0, 1, 2, 3, 4, 5, 6]));
  });

  it("maps all graph nodes cleanly onto 6 gates with real rule & threshold counts", () => {
    expect(ARCH_GATES).toHaveLength(6);
    const mapped = new Set(ARCH_GATES.flatMap((g) => g.nodeIds));
    for (const n of ARCH_NODES) {
      expect(mapped.has(n.id), `Unmapped node: ${n.id}`).toBe(true);
    }
    expect(ARCH_GATES[2].line1()).toContain(
      String(WORKFLOW_RULES.filter((r) => r.category !== "system").length)
    );
    expect(ARCH_GATES[2].line1()).toContain(String(SECRET_PATTERN_RULES.length));
    expect(ARCH_GATES[3].line2()).toContain(String(CI_GATE_THRESHOLD));
  });
});
