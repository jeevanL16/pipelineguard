import data from "./sampleScan.json";
import type { Severity } from "../rules/schemas";

export interface SampleFinding {
  rule_id: string;
  title: string;
  file: string;
  line: number | null;
  sourceLine: number | null;
  severity: Severity;
  message: string;
  snippet: string;
  fingerprint: string;
}

export interface SampleScan {
  path: string;
  code: string;
  score: number;
  grade: string;
  gate: "PASS" | "BLOCK";
  exitCode: number;
  evidenceDigest: string;
  workflowDigest: string;
  findings: SampleFinding[];
  jobs: { id: string; steps: { label: string; line: number | null }[] }[];
}

export const sampleReport = data as {
  threshold: number;
  before: SampleScan;
  after: SampleScan;
  diff: string[];
};
