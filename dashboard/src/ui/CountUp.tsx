import React, { useEffect, useRef } from "react";
import { MOTION } from "../motion/motion";
import { useMotionInView } from "../motion/useMotionInView";

export function CountUp({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const lastValue = useRef<number | null>(null);
  const active = useMotionInView(ref);
  const formatted = value.toLocaleString();

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (!active) {
      node.textContent = formatted;
      return;
    }
    const start = lastValue.current ?? 0;
    lastValue.current = value;
    if (start === value) return;
    let frame = 0;
    const started = performance.now();
    const update = (now: number) => {
      const progress = Math.min(1, (now - started) / MOTION.counterMs);
      const eased = 1 - (1 - progress) ** 3;
      node.textContent = Math.round(start + (value - start) * eased).toLocaleString();
      if (progress < 1) frame = requestAnimationFrame(update);
    };
    frame = requestAnimationFrame(update);
    return () => cancelAnimationFrame(frame);
  }, [active, formatted, value]);

  return <><span className="sr-only">{formatted}</span><span aria-hidden="true" ref={ref}>{formatted}</span></>;
}
