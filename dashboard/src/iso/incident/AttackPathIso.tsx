import React from "react";
import type { IncidentPathSpec } from "../../features/landing/components/incidentPaths";
import { StageFlow, type SceneStage } from "../StageFlow";

const OBJECTS = ["file", "gate", "execution", "action"] as const;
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
  const stages = pathSpec.nodes.map((node, index): SceneStage => ({
    id: node.id,
    title: TITLES[index],
    caption: node.isTerminal && guardEnabled ? "Runner protected" : CAPTIONS[pathSpec.id][index],
    detail: node.isGatePoint ? `${guardEnabled ? "BLOCK · " : ""}${pathSpec.ruleId}` : node.isTerminal && guardEnabled ? "Prevented" : "",
    object: OBJECTS[index],
    tone: node.isTerminal ? (guardEnabled ? "safe" : "block") : node.isGatePoint && guardEnabled ? "block" : undefined,
  }));
  return <StageFlow key={`${pathSpec.id}:${guardEnabled}`} name="attack-path" stages={stages}
    label={`${pathSpec.tabLabel} path`} stopAt={guardEnabled ? 1 : undefined} />;
}
