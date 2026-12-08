import React, { useEffect, useRef, useState } from "react";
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
import { ARCH_GATES, type GateStageSpec } from "./graph";

const gateAxis = (k: number) => 2.0 + 2.7 * k;
const STEP_DX = 2.7 * ISO_UNIT;
const STEP_DY = (2.7 * ISO_UNIT) / 2;

export interface ArchitectureIsoProps {
  selectedGateId: GateStageSpec["id"] | null;
  onSelectGate: (id: GateStageSpec["id"] | null) => void;
  tracingFinding: boolean;
  replayNonce: number;
}

export function ArchitectureIso({
  selectedGateId,
  onSelectGate,
  tracingFinding,
  replayNonce,
}: ArchitectureIsoProps) {
  const sceneRef = useRef<SVGSVGElement>(null);
  const active = useMotionInView(sceneRef);
  const [step, setStep] = useState({ key: "", index: ARCH_GATES.length });
  const key = `${replayNonce}:${tracingFinding}`;
  const hop = step.key === key ? step.index : 0;
  const settledCount = active ? hop : ARCH_GATES.length;
  const traceHop = Math.min(settledCount, ARCH_GATES.length - 1);
  const activeGateIndex = active && hop < ARCH_GATES.length ? hop : null;

  useEffect(() => {
    if (!active || hop >= ARCH_GATES.length) return;
    const timer = window.setTimeout(() => setStep({ key, index: hop + 1 }), MOTION.packetTravelMs);
    return () => window.clearTimeout(timer);
  }, [active, hop, key]);

  useEffect(() => {
    const packet = sceneRef.current?.querySelector("[data-moving-packet]");
    if (!active || !packet || activeGateIndex === 0 || typeof packet.animate !== "function") return;
    const animation = packet.animate(
      [{ transform: `translate(${-STEP_DX}px, ${-STEP_DY}px)` }, { transform: "none" }],
      { duration: MOTION.packetTravelMs, easing: "ease-in-out" }
    );
    return () => animation.cancel();
  }, [active, activeGateIndex, key]);

  const railPts = [
    projectIso(0.6, -0.2, 0),
    projectIso(gateAxis(5), -0.2, 0),
    projectIso(gateAxis(5), 0.2, 0),
    projectIso(0.6, 0.2, 0),
  ];

  return (
    <svg
      ref={sceneRef}
      data-iso-scene="architecture"
      viewBox="-96 -159 1177 710"
      className="block w-full h-auto select-none"
      role="group"
      aria-label="Six isometric PipelineGuard stages from Sources through Parse, Detect, Score, Record, to Act"
    >
      {/* Shared isometric rail connecting all 6 plates */}
      <polygon
        points={pointsToString(railPts)}
        fill="var(--pg-iso-rail)"
        stroke="var(--pg-line-strong)"
        strokeWidth={1}
        strokeLinejoin="round"
      />

      {/* Hard-edged flat 7% contact shadows under every plate */}
      {ARCH_GATES.map((gate, k) => {
        const a = gateAxis(k);
        return (
          <IsoContactShadow
            key={`shadow-${gate.id}`}
            a0={a - 1.0}
            a1={a + 1.0}
            b0={-1.5}
            b1={1.5}
          />
        );
      })}

      {/* Plates in painter's order (separate pass before gates, matching reference) */}
      {ARCH_GATES.map((gate, k) => {
        const a = gateAxis(k);
        const isSelected = selectedGateId === gate.id;
        const plateTones = isSelected
          ? { ...ISO_TONES.panel, stroke: "var(--pg-primary)" }
          : ISO_TONES.panel;
        return (
          <g
            key={`plate-${gate.id}`}
            data-gate={gate.id}
            style={{ opacity: selectedGateId && !isSelected ? 0.62 : 1 }}
          >
            <IsoBox a0={a - 1.0} a1={a + 1.0} b0={-1.5} b1={1.5} z0={0} z1={7} tones={plateTones} />
          </g>
        );
      })}

      {/* Gates & Packets in strict painter's order (far post, packet, near post, lintel + notch) */}
      {ARCH_GATES.map((gate, k) => {
        const a = gateAxis(k);
        const passed = k < settledCount;
        const isLit = gate.notchPassed && passed;
        const isSelected = selectedGateId === gate.id;
        const isHopTarget = activeGateIndex === k;
        const isTraced = tracingFinding && k <= traceHop;

        const plateTones = isSelected
          ? { ...ISO_TONES.panel, stroke: "var(--pg-primary)" }
          : ISO_TONES.panel;
        const packetToneKey = tracingFinding
          ? isTraced
            ? k >= 4
              ? "primary"
              : "critical"
            : gate.packetTone
          : gate.packetTone;
        const packetTones = ISO_TONES[packetToneKey];
        const notchTones =
          isLit || (tracingFinding && k >= 4 && k <= traceHop)
            ? ISO_TONES.primary
            : ISO_TONES.notchIdle;

        return (
          <g
            key={gate.id}
            data-gate={gate.id}
            style={{
              opacity:
                selectedGateId && !isSelected
                  ? 0.62
                  : tracingFinding && k > traceHop
                  ? 0.55
                  : 1,
            }}
          >
            {/* Far post (b = -1.15..-0.75) */}
            <IsoBox
              a0={a - 0.22}
              a1={a + 0.22}
              b0={-1.15}
              b1={-0.75}
              z0={7}
              z1={92}
              tones={plateTones}
            />
            {/* Packet resting inside gate opening */}
            <g data-moving-packet={isHopTarget || undefined}>
              {(passed || isHopTarget || tracingFinding) && (
                <IsoBox
                  a0={a - 0.22}
                  a1={a + 0.22}
                  b0={-0.22}
                  b1={0.22}
                  z0={7}
                  z1={27}
                  tones={packetTones}
                />
              )}
            </g>
            {/* Near post (b = 0.75..1.15) */}
            <IsoBox
              a0={a - 0.22}
              a1={a + 0.22}
              b0={0.75}
              b1={1.15}
              z0={7}
              z1={92}
              tones={plateTones}
            />
            {/* Gate lintel & status notch */}
            <IsoBox
              a0={a - 0.22}
              a1={a + 0.22}
              b0={-1.15}
              b1={1.15}
              z0={92}
              z1={110}
              tones={plateTones}
            />
            <IsoBox
              a0={a - 0.14}
              a1={a + 0.14}
              b0={-0.32}
              b1={0.32}
              z0={110}
              z1={115}
              tones={notchTones}
            />
          </g>
        );
      })}

      {/* Leader lines and non-overlapping label cards rendered strictly last */}
      {ARCH_GATES.map((gate, k) => {
        const [x, y] = projectIso(gateAxis(k), 0, 115);
        return (
          <IsoLabelCard
            key={`card-${gate.id}`}
            id={gate.id}
            anchorX={x}
            anchorY={y}
            title={gate.title}
            line1={gate.line1()}
            line2={gate.line2()}
            width={174}
            height={62}
            offsetX={18}
            offsetY={-63}
            selected={selectedGateId === gate.id}
            onSelect={() => onSelectGate(selectedGateId === gate.id ? null : gate.id)}
          />
        );
      })}
    </svg>
  );
}
