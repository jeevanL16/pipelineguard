import { sampleReport } from "../generated/sampleData";
import type { FlowNode, FlowSpec } from "./FlowGraph";

const scan = sampleReport.before;
const finding = scan.findings.find(({ rule_id, snippet, sourceLine }) =>
  rule_id === "PG-WF-019" && sourceLine !== null && snippet.startsWith("uses: actions/checkout@"));
if (!finding) throw new Error("The fixture must include a mutable action finding");

const evidence = {
  file: `${finding.file}:${finding.sourceLine}`,
  snippet: finding.sourceLine ? scan.code.split("\n")[finding.sourceLine - 1] : finding.snippet,
  diff: sampleReport.diff,
};

function flow(id: string, label: string, nodes: readonly FlowNode[], terminalId?: string): FlowSpec {
  return { id, label, nodes, evidence, terminalId,
    edges: nodes.slice(1).map((node, index) => ({ from: nodes[index].id, to: node.id })),
  };
}

const sources: FlowNode = {
  id: "sources", title: "Sources", summary: "Workflow files",
  payload: { kind: "source", path: scan.path },
  detail: "Find workflow YAML under .github/workflows. File contents supply the scan input."
};
const parse: FlowNode = {
  id: "parse", title: "Parse", summary: "Jobs and steps",
  payload: { kind: "parse", jobs: scan.jobs },
  detail: "The Python parser maps jobs and steps to their source lines before detection."
};
const detect: FlowNode = {
  id: "detect", title: "Detect", summary: `${scan.findings.length} sample findings`,
  payload: { kind: "detect", findings: scan.findings },
  detail: evidence.file + " is one source location reported by the workflow scanner."
};
const score: FlowNode = {
  id: "score", title: "Score", summary: "Risk gate",
  payload: { kind: "score", value: scan.score, threshold: sampleReport.threshold },
  detail: `The sample scored ${scan.score}/100. The scan-run gate blocks at ${sampleReport.threshold} or higher.`
};
const record: FlowNode = {
  id: "record", title: "Record", summary: "Scan evidence",
  payload: { kind: "record", digest: scan.evidenceDigest },
  detail: "The sample digest is computed from the scanner report. The console stores findings and scan runs, and records status changes in its audit log."
};
const act: FlowNode = {
  id: "act", title: "Act", summary: "Gate decision",
  payload: { kind: "decision", status: scan.gate === "BLOCK" ? "block" : "pass", label: scan.gate,
    note: `Scanner exit ${scan.exitCode} · Review findings` },
  detail: "Review the finding and its rule guidance before changing triage status or rescanning."
};

export const repositoryFlow = flow("how-it-works", "Repository to audit log", [
  { ...sources, id: "connect", title: "Connect", summary: "Resolve workflow files" },
  { ...parse, id: "scan", title: "Scan", summary: "Parse jobs and inspect rules", detail: detect.detail },
  score, record,
]);

export const detectionFlow = flow("architecture", "Detection to triage", [sources, parse, detect, score, record, act]);

export function incidentFlow(guarded: boolean): FlowSpec {
  return flow("attack-path", "Mutable action path", [
    { ...sources, id: "input", title: "Workflow input", summary: "Mutable action tag",
      payload: { kind: "source", path: scan.path, line: finding?.sourceLine } },
    { id: "gate", title: "CI gate", summary: "Sample scan",
      payload: { kind: "decision", status: guarded ? "block" : "neutral",
        label: guarded ? `${scan.gate} · ${finding?.rule_id}` : "Gate disabled", note: guarded ? `Risk ${scan.score}/100` : "Job can continue" },
      detail: guarded ? "The guard stops this sample before the job starts." : "The simulation shows what a job could do when the guard is disabled." },
    { id: "execution", title: "Execution", summary: "Resolve action reference",
      payload: { kind: "execution", title: guarded ? "Not reached" : "Runner job", context: guarded ? "Guard stops at the CI gate" : "A tag can resolve to a new revision" },
      detail: "Pin a reviewed action to an immutable commit before running it with workflow permissions." },
    { id: "outcome", title: "Outcome", summary: guarded ? "Runner protected" : "Runner impact",
      payload: { kind: "decision", status: guarded ? "pass" : "neutral", label: guarded ? "Job prevented" : "Possible exposure",
        note: guarded ? "Action cannot reach the runner" : "The simulation has not reached the runner" },
      onArrival: guarded ? undefined : { kind: "decision", status: "block", label: "Runner impact", note: "A changed action could run with workflow permissions" },
      detail: guarded ? "The sample illustrates a blocked decision. No action is executed." :
        "Without the guard, a changed action could run with workflow permissions. This is a simulated outcome." },
  ], guarded ? "gate" : undefined);
}
