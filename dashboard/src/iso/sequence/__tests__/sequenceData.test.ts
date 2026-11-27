import { describe, expect, it } from "vitest";
import {
  buildParsedAstNodes,
  computeGateSequenceSummary,
} from "../sequenceData";
import { HERO_BROKEN_WORKFLOW } from "../../../rules/sampleWorkflows";
import { CI_GATE_THRESHOLD } from "../../../rules/analyzer";

describe("HowItWorks isometric sequence real data derivation", () => {
  it("builds non-empty AST tree nodes from the parsed sample document", () => {
    const nodes = buildParsedAstNodes(HERO_BROKEN_WORKFLOW, ".github/workflows/ci.yml");
    expect(nodes.length).toBeGreaterThanOrEqual(4);
    expect(nodes[0].id).toBe("ast-workflow");
  });

  it("derives real counts, risk score, and CI gate threshold from analyzer", () => {
    const summary = computeGateSequenceSummary();
    expect(summary.workflowPaths.length).toBeGreaterThanOrEqual(2);
    expect(summary.analysis.findings.length).toBe(7);
    expect(summary.analysis.risk.score).toBe(100);
    expect(summary.threshold).toBe(CI_GATE_THRESHOLD);
  });
});
