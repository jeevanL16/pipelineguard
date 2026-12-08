import React from "react";
import type { IncidentPathSpec } from "../../features/landing/components/incidentPaths";
import { IsometricScene } from "../IsometricScene";
import type { IsoToneKind } from "../kit";

const TITLES = ["Workflow input", "CI gate", "Execution", "Outcome"] as const;
const CAPTIONS = {
  "unpinned-action": ["Mutable action", "Commit SHA check", "Tag retargeted", "Runner impact"],
  "exposed-secret": ["Shell output", "Secret pattern scan", "Unmasked log", "Credential leak"],
  "tampered-artifact": ["Built artifact", "SHA-256 check", "Changed package", "Release impact"],
} as const;

export function AttackPathIso({ pathSpec, guardEnabled }: {
  pathSpec: IncidentPathSpec;
  guardEnabled: boolean;
}) {
  const stages = pathSpec.nodes.map((node, index) => ({
    id: node.id,
    title: TITLES[index],
    caption: CAPTIONS[pathSpec.id][index],
    detail: node.isGatePoint ? pathSpec.ruleId : node.isTerminal && guardEnabled ? "Prevented" : "",
    legend: node.label,
    gate: Boolean(node.isGatePoint),
    tone: (guardEnabled && node.isGatePoint ? "primary" : pathSpec.severity.toLowerCase()) as IsoToneKind,
  }));
  return <IsometricScene key={`${pathSpec.id}:${guardEnabled}`} name="attack-path" stages={stages}
    label={`${pathSpec.tabLabel} path`} stopAt={guardEnabled ? 1 : undefined} />;
}
