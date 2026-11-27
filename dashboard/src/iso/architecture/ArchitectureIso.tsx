import React, { useEffect, useRef, useState } from "react";
import { MOTION, prefersReducedMotion } from "../../motion/motion";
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
const ENTER_MS = MOTION.surfaceEnter.duration * 1000;

export interface ArchitectureIsoProps {
  selectedGateId: GateStageSpec["id"] | null;
  onSelectGate: (id: GateStageSpec["id"] | null) => void;
  tracingFinding: boolean;
  replayNonce: number;
  inView: boolean;
}

export function ArchitectureIso({
  selectedGateId,
  onSelectGate,
  tracingFinding,
  replayNonce,
  inView,
}: ArchitectureIsoProps) {
  const [settledCount, setSettledCount] = useState<number>(() =>
    prefersReducedMotion() ? 6 : 0
  );
  const [traceHop, setTraceHop] = useState<number>(5);
  const [activeHop, setActiveHop] = useState<number | null>(null);
  const packetRef = useRef<SVGGElement | null>(null);
  const tracePacketRef = useRef<SVGGElement | null>(null);

  // Entry & replay animation: one packet steps across gates (240ms surface-enter per hop), no loop
  useEffect(() => {
    if (!inView && replayNonce === 0) return;
    if (prefersReducedMotion()) {
      setSettledCount(6);
      setActiveHop(null);
      return;
    }

    let cancelled = false;
    let hop = 0;
    setSettledCount(0);
    setActiveHop(0);

    const runHop = () => {
      if (cancelled) return;
      setActiveHop(hop);
      const el = packetRef.current;
      if (el && hop > 0 && typeof el.animate === "function") {
        el.animate(
          [
            { transform: `translate(${(-STEP_DX).toFixed(1)}px, ${(-STEP_DY).toFixed(1)}px)` },
            { transform: "translate(0px, 0px)" },
          ],
          { duration: ENTER_MS, easing: "cubic-bezier(0.2, 0, 0, 1)", fill: "none" }
        );
      }

      const timer = window.setTimeout(() => {
        if (cancelled) return;
        hop += 1;
        setSettledCount(hop);
        if (hop < ARCH_GATES.length) {
          runHop();
        } else {
          setActiveHop(null);
        }
      }, ENTER_MS);

      return timer;
    };

    const firstTimer = runHop();
    return () => {
      cancelled = true;
      if (firstTimer !== undefined) window.clearTimeout(firstTimer);
    };
  }, [inView, replayNonce]);

  // "Trace a finding": a single severity-colored finding packet hops across gates once
  useEffect(() => {
    if (!tracingFinding) {
      setTraceHop(5);
      return;
    }
    if (prefersReducedMotion()) {
      setTraceHop(5);
      return;
    }

    let cancelled = false;
    let step = 0;
    const timers: number[] = [];

    const advance = () => {
      if (cancelled) return;
      setTraceHop(step);
      const el = tracePacketRef.current;
      if (el && step > 0 && typeof el.animate === "function") {
        el.animate(
          [
            { transform: `translate(${(-STEP_DX).toFixed(1)}px, ${(-STEP_DY).toFixed(1)}px)` },
            { transform: "translate(0px, 0px)" },
          ],
          { duration: ENTER_MS, easing: "cubic-bezier(0.2, 0, 0, 1)", fill: "none" }
        );
      }
      if (step < ARCH_GATES.length - 1) {
        step += 1;
        timers.push(window.setTimeout(advance, ENTER_MS));
      }
    };

    advance();
    return () => {
      cancelled = true;
      timers.forEach((t) => window.clearTimeout(t));
    };
  }, [tracingFinding]);

  const railPts = [
    projectIso(0.6, -0.2, 0),
    projectIso(gateAxis(5), -0.2, 0),
    projectIso(gateAxis(5), 0.2, 0),
    projectIso(0.6, 0.2, 0),
  ];

  const activeGateIndex = tracingFinding ? traceHop : activeHop;

  return (
    <svg
      data-iso-scene="architecture"
      viewBox="-96 -159 1177 710"
      className="block w-full h-auto select-none"
      role="img"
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
        const passed = k < settledCount || prefersReducedMotion();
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
            <g
              ref={
                tracingFinding && isHopTarget
                  ? tracePacketRef
                  : !tracingFinding && isHopTarget
                  ? packetRef
                  : undefined
              }
            >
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
