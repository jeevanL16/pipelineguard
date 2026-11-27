import React from "react";
import { ISO_TONES, IsoBox, IsoContactShadow } from "../iso/kit";

/**
 * Small ~120px isometric gate rendered cleanly from src/iso/kit.tsx
 * for empty and first-run dashboard states.
 */
export function IsoEmptyGate({ className = "" }: { className?: string }) {
  const unit = 44;

  return (
    <svg
      width="120"
      height="90"
      viewBox="-100 -44 200 150"
      aria-hidden="true"
      className={`block shrink-0 ${className}`}
    >
      <IsoContactShadow a0={0} a1={2.0} b0={0} b1={2.0} offset={0.22} unit={unit} />
      <IsoBox a0={0} a1={2.0} b0={0} b1={2.0} z0={0} z1={10} tones={ISO_TONES.panel} unit={unit} />
      {/* Far post, near post, overhead lintel, and top verdigris seal */}
      <IsoBox a0={0.76} a1={1.24} b0={0.26} b1={0.58} z0={10} z1={54} tones={ISO_TONES.panel} unit={unit} />
      <IsoBox a0={0.76} a1={1.24} b0={1.42} b1={1.74} z0={10} z1={54} tones={ISO_TONES.panel} unit={unit} />
      <IsoBox a0={0.76} a1={1.24} b0={0.26} b1={1.74} z0={54} z1={69} tones={ISO_TONES.panel} unit={unit} />
      <IsoBox a0={0.84} a1={1.16} b0={0.78} b1={1.22} z0={69} z1={76} tones={ISO_TONES.primary} unit={unit} />
    </svg>
  );
}
