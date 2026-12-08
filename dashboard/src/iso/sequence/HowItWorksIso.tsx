import React, { useEffect, useRef } from "react";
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
import type { GateSequenceSummary } from "./sequenceData";

const gateAxis = (k: number) => 2.0 + 3.0 * k;
const TOTAL_DX = 3 * 3.0 * ISO_UNIT; // 504
const TOTAL_DY = (3 * 3.0 * ISO_UNIT) / 2; // 252

export interface HowItWorksIsoProps {
  summary: GateSequenceSummary;
  digestHex: string | null;
  replayTrigger: number;
}

export function HowItWorksIso({
  summary,
  digestHex,
  replayTrigger,
}: HowItWorksIsoProps) {
  const packetGroupRef = useRef<SVGGElement | null>(null);
  const sceneRef = useRef<SVGSVGElement>(null);
  const active = useMotionInView(sceneRef);

  // WAAPI manual replay when user clicks "Show sequence again"
  useEffect(() => {
    if (replayTrigger === 0 || !active) return;
    const el = packetGroupRef.current;
    if (!el || typeof el.animate !== "function") return;
    const animation = el.animate(
      [
        { transform: "translate(0px, 0px)" },
        { transform: `translate(${TOTAL_DX}px, ${TOTAL_DY}px)` },
      ],
      {
        duration: MOTION.packetTravelMs * 3,
        easing: "ease-in-out",
      }
    );
    return () => animation.cancel();
  }, [active, replayTrigger]);

  const railPts = [
    projectIso(0.6, -0.2, 0),
    projectIso(gateAxis(3), -0.2, 0),
    projectIso(gateAxis(3), 0.2, 0),
    projectIso(0.6, 0.2, 0),
  ];

  const stages = [
    {
      id: "seq-connect",
      title: "1. Connect",
      line1: `${summary.workflowPaths.length} workflow files`,
      line2: ".github/workflows",
      packetTone: ISO_TONES.neutral,
      lit: false,
    },
    {
      id: "seq-scan",
      title: "2. Scan",
      line1: `${summary.astNodes.length} AST nodes`,
      line2: `${summary.analysis.findings.length} hits detected`,
      packetTone: ISO_TONES.critical,
      lit: false,
    },
    {
      id: "seq-score",
      title: "3. Score",
      line1: `Risk ${summary.analysis.risk.score}/100 · ${summary.analysis.risk.grade}`,
      line2: `CI gate threshold ${summary.threshold}`,
      packetTone: ISO_TONES.high,
      lit: false,
    },
    {
      id: "seq-record",
      title: "4. Record",
      line1: `sha256:${digestHex ?? "pending"}`,
      line2: "Immutable audit lock",
      packetTone: ISO_TONES.primary,
      lit: true,
    },
  ] as const;

  const a0Packet = gateAxis(0);

  return (
    <svg
      ref={sceneRef}
      data-iso-scene="how-it-works"
      viewBox="-100 -162 920 568"
      className="block w-full h-auto select-none"
      role="img"
      aria-label="Four isometric PipelineGuard sequence stages along the rail: Connect, Scan, Score, Record"
    >
      {/* Shared isometric rail */}
      <polygon
        points={pointsToString(railPts)}
        fill="var(--pg-iso-rail)"
        stroke="var(--pg-line-strong)"
        strokeWidth={1}
        strokeLinejoin="round"
      />

      {/* Flat 7% ink contact shadows */}
      {stages.map((st, k) => {
        const a = gateAxis(k);
        return (
          <IsoContactShadow
            key={`shadow-${st.id}`}
            a0={a - 1.0}
            a1={a + 1.0}
            b0={-1.5}
            b1={1.5}
          />
        );
      })}

      {/* Plates */}
      {stages.map((st, k) => {
        const a = gateAxis(k);
        return (
          <g key={`plate-${st.id}`} data-gate={st.id}>
            <IsoBox a0={a - 1.0} a1={a + 1.0} b0={-1.5} b1={1.5} z0={0} z1={7} tones={ISO_TONES.panel} />
          </g>
        );
      })}

      {/* Far posts (before packets so traveling packet passes cleanly inside every opening) */}
      {stages.map((st, k) => {
        const a = gateAxis(k);
        return (
          <g key={`far-${st.id}`} data-gate={st.id}>
            <IsoBox a0={a - 0.22} a1={a + 0.22} b0={-1.15} b1={-0.75} z0={7} z1={92} tones={ISO_TONES.panel} />
          </g>
        );
      })}

      {/* Resting stage packets + CSS scroll-driven progress packet gliding along the rail */}
      {stages.map((st, k) => {
        const a = gateAxis(k);
        return (
          <IsoBox
            key={`pkg-${st.id}`}
            a0={a - 0.22}
            a1={a + 0.22}
            b0={-0.22}
            b1={0.22}
            z0={7}
            z1={27}
            tones={st.packetTone}
          />
        );
      })}

      <g ref={packetGroupRef} style={{ transform: `translate(${TOTAL_DX}px, ${TOTAL_DY}px)` }}>
        <IsoBox
          a0={a0Packet - 0.18}
          a1={a0Packet + 0.18}
          b0={-0.18}
          b1={0.18}
          z0={27}
          z1={43}
          tones={ISO_TONES.primary}
        />
      </g>

      {/* Near posts, lintels & status notches */}
      {stages.map((st, k) => {
        const a = gateAxis(k);
        return (
          <g key={`near-${st.id}`} data-gate={st.id}>
            <IsoBox a0={a - 0.22} a1={a + 0.22} b0={0.75} b1={1.15} z0={7} z1={92} tones={ISO_TONES.panel} />
            <IsoBox a0={a - 0.22} a1={a + 0.22} b0={-1.15} b1={1.15} z0={92} z1={110} tones={ISO_TONES.panel} />
            <IsoBox
              a0={a - 0.14}
              a1={a + 0.14}
              b0={-0.32}
              b1={0.32}
              z0={110}
              z1={115}
              tones={st.lit ? ISO_TONES.primary : ISO_TONES.notchIdle}
            />
          </g>
        );
      })}

      {/* Cards & leaders strictly last */}
      {stages.map((st, k) => {
        const [x, y] = projectIso(gateAxis(k), 0, 115);
        return (
          <IsoLabelCard
            key={`card-${st.id}`}
            id={st.id}
            anchorX={x}
            anchorY={y}
            title={st.title}
            line1={st.line1}
            line2={st.line2}
            width={176}
            height={62}
            offsetX={20}
            offsetY={-63}
          />
        );
      })}
    </svg>
  );
}
