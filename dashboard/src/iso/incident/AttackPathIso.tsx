import React, { useEffect, useRef } from "react";
import type { IncidentPathSpec } from "../../features/landing/components/incidentPaths";
import { MOTION } from "../../motion/motion";
import { useMotionInView } from "../../motion/useMotionInView";
import {
  ISO_TONES,
  ISO_UNIT,
  IsoBox,
  IsoContactShadow,
  IsoLabelCard,
  pointsToString,
  projectIso,
} from "../kit";

const gateAxis = (k: number) => 2.0 + 3.0 * k;
const STEP_DX = 3.0 * ISO_UNIT; // 168
const STEP_DY = (3.0 * ISO_UNIT) / 2; // 84

export interface AttackPathIsoProps {
  pathSpec: IncidentPathSpec;
  guardEnabled: boolean;
}

export function AttackPathIso({ pathSpec, guardEnabled }: AttackPathIsoProps) {
  const packetRef = useRef<SVGGElement | null>(null);
  const sceneRef = useRef<SVGSVGElement>(null);
  const active = useMotionInView(sceneRef);

  // WAAPI single-shot hop transition when switching mode or incident tab
  useEffect(() => {
    if (!active) return;
    const el = packetRef.current;
    if (!el || typeof el.animate !== "function") return;
    const targetHop = guardEnabled ? 1 : 3;
    const animation = el.animate(
      [
        {
          transform: `translate(${(-targetHop * STEP_DX * 0.4).toFixed(1)}px, ${(
            -targetHop *
            STEP_DY *
            0.4
          ).toFixed(1)}px)`,
        },
        { transform: "translate(0px, 0px)" },
      ],
      { duration: MOTION.packetTravelMs, easing: "ease-in-out" }
    );
    return () => animation.cancel();
  }, [active, guardEnabled, pathSpec.id]);

  const railPts = [
    projectIso(0.6, -0.2, 0),
    projectIso(gateAxis(3), -0.2, 0),
    projectIso(gateAxis(3), 0.2, 0),
    projectIso(0.6, 0.2, 0),
  ];

  const packetStageIdx = guardEnabled ? 1 : 3;
  const aPacket = guardEnabled ? gateAxis(1) - 0.55 : gateAxis(3);
  const packetTone =
    pathSpec.severity === "CRITICAL" ? ISO_TONES.critical : ISO_TONES.high;

  return (
    <svg
      ref={sceneRef}
      data-iso-scene="attack-path"
      viewBox="-100 -162 920 568"
      className="block w-full h-auto select-none"
      role="img"
      aria-label={`${pathSpec.tabLabel} isometric attack path (${
        guardEnabled ? `blocked by ${pathSpec.ruleId}` : "unblocked"
      })`}
    >
      {/* Shared isometric rail */}
      <polygon
        points={pointsToString(railPts)}
        fill="var(--pg-iso-rail)"
        stroke="var(--pg-line-strong)"
        strokeWidth={1}
        strokeLinejoin="round"
      />

      {/* Ground shadows */}
      {pathSpec.nodes.map((node, k) => {
        const a = gateAxis(k);
        return (
          <IsoContactShadow
            key={`shadow-${node.id}`}
            a0={a - 1.0}
            a1={a + 1.0}
            b0={-1.5}
            b1={1.5}
          />
        );
      })}

      {/* Plates */}
      {pathSpec.nodes.map((node, k) => {
        const a = gateAxis(k);
        const dimmed = guardEnabled && k > 1;
        const gateHighlight = guardEnabled && node.isGatePoint;
        const terminalAlert = !guardEnabled && node.isTerminal;
        const plateTones = gateHighlight
          ? { ...ISO_TONES.panel, stroke: "var(--pg-primary)" }
          : terminalAlert
          ? { ...ISO_TONES.panel, stroke: "var(--pg-critical)" }
          : ISO_TONES.panel;
        return (
          <g key={`plate-${node.id}`} data-gate={node.id} opacity={dimmed ? 0.42 : 1}>
            <IsoBox a0={a - 1.0} a1={a + 1.0} b0={-1.5} b1={1.5} z0={0} z1={7} tones={plateTones} />
          </g>
        );
      })}

      {/* Far post of security guard gate at k = 1 */}
      {(() => {
        const a1 = gateAxis(1);
        const gateTones = guardEnabled
          ? { ...ISO_TONES.panel, stroke: "var(--pg-primary)" }
          : ISO_TONES.panel;
        return (
          <g data-gate={pathSpec.nodes[1].id} opacity={guardEnabled ? 1 : 0.45}>
            <IsoBox a0={a1 - 0.22} a1={a1 + 0.22} b0={-1.15} b1={-0.75} z0={7} z1={92} tones={gateTones} />
          </g>
        );
      })()}

      {/* Attack packet: either stopped ahead of Gate k=1 (With guard) or reached terminal k=3 (Without guard) */}
      <g ref={packetRef}>
        <IsoBox
          a0={aPacket - 0.24}
          a1={aPacket + 0.24}
          b0={-0.24}
          b1={0.24}
          z0={7}
          z1={29}
          tones={packetTone}
        />
      </g>

      {/* Near post, lintel, and verdigris blocking notch of Gate k = 1 */}
      {(() => {
        const a1 = gateAxis(1);
        const gateTones = guardEnabled
          ? { ...ISO_TONES.panel, stroke: "var(--pg-primary)" }
          : ISO_TONES.panel;
        return (
          <g data-gate={pathSpec.nodes[1].id} opacity={guardEnabled ? 1 : 0.45}>
            <IsoBox a0={a1 - 0.22} a1={a1 + 0.22} b0={0.75} b1={1.15} z0={7} z1={92} tones={gateTones} />
            <IsoBox a0={a1 - 0.22} a1={a1 + 0.22} b0={-1.15} b1={1.15} z0={92} z1={110} tones={gateTones} />
            <IsoBox
              a0={a1 - 0.14}
              a1={a1 + 0.14}
              b0={-0.32}
              b1={0.32}
              z0={110}
              z1={115}
              tones={guardEnabled ? ISO_TONES.primary : ISO_TONES.notchIdle}
            />
          </g>
        );
      })()}

      {/* Label cards rendered last with zero overlap */}
      {pathSpec.nodes.map((node, k) => {
        const [x, y] = projectIso(gateAxis(k), 0, 115);
        const shortLines = splitStageLabel(node.label);
        const title = node.isGatePoint
          ? guardEnabled
            ? `Blocked: ${pathSpec.ruleId}`
            : `Gate: ${pathSpec.ruleId}`
          : node.isTerminal
          ? !guardEnabled
            ? "Impact reached"
            : "Prevented"
          : `Step ${k + 1}`;
        const cardLine1 = shortLines[0];
        const cardLine2 =
          node.isGatePoint && guardEnabled ? pathSpec.cwe : shortLines[1] || `Stage ${k + 1}`;

        return (
          <IsoLabelCard
            key={`card-${node.id}`}
            id={node.id}
            anchorX={x}
            anchorY={y}
            title={title}
            line1={cardLine1}
            line2={cardLine2}
            width={176}
            height={62}
            offsetX={20}
            offsetY={-63}
            selected={k === packetStageIdx}
          />
        );
      })}
    </svg>
  );
}

function splitStageLabel(text: string): [string, string] {
  const words = text.split(" ");
  if (words.length <= 2) return [text, ""];
  const mid = Math.ceil(words.length / 2);
  return [words.slice(0, mid).join(" "), words.slice(mid).join(" ")];
}
