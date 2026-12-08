import React, { useId, useRef } from "react";
import { useMotionInView } from "../motion/useMotionInView";

export function GateRadar() {
  const shade = useId();
  const ref = useRef<SVGSVGElement>(null);
  const active = useMotionInView(ref);
  return (
    <svg ref={ref} aria-hidden="true" className="pg-gate-radar" viewBox="0 0 320 320"
      data-motion={active ? "running" : "paused"}>
      <defs>
        <linearGradient id={shade} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop stopColor="var(--pg-primary)" stopOpacity=".26" />
          <stop offset="1" stopColor="var(--pg-raised)" />
        </linearGradient>
      </defs>
      <g fill="none" stroke="var(--pg-line-strong)" opacity=".55">
        <circle cx="160" cy="160" r="143" strokeDasharray="2 8" vectorEffect="non-scaling-stroke" />
        <circle cx="160" cy="160" r="118" vectorEffect="non-scaling-stroke" />
        <circle cx="160" cy="160" r="87" vectorEffect="non-scaling-stroke" />
        <path d="M24 160h272M160 24v272" vectorEffect="non-scaling-stroke" />
      </g>
      <g className="pg-radar-sweep">
        <path d="M160 160V42a118 118 0 0 1 83 34Z" fill={`url(#${shade})`} opacity=".58" />
        <path d="M160 160V42" stroke="var(--pg-primary)" vectorEffect="non-scaling-stroke" />
        <circle cx="160" cy="42" r="4" fill="var(--pg-primary)" />
      </g>
      <path d="M160 104l50 20v36c0 32-19 50-50 63-31-13-50-31-50-63v-36Z"
        fill={`url(#${shade})`} stroke="var(--pg-primary)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
      <path d="m138 161 15 14 28-31" fill="none" stroke="var(--pg-pass)" strokeWidth="3"
        strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
