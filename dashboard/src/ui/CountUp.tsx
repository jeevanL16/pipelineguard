import React, { useEffect, useRef } from "react";
import { MOTION } from "../motion/motion";
import { useMotionInView } from "../motion/useMotionInView";

export function CountUp({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const animated = useRef(false);
  const active = useMotionInView(ref);
  const formatted = value.toLocaleString();

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (!active || animated.current || value === 0) {
      node.textContent = formatted;
      return;
    }
    animated.current = true;
    let frame = 0;
    const started = performance.now();
    const update = (now: number) => {
      const progress = Math.min(1, (now - started) / MOTION.counterMs);
      const eased = 1 - (1 - progress) ** 3;
      node.textContent = Math.round(value * eased).toLocaleString();
      if (progress < 1) frame = requestAnimationFrame(update);
    };
    frame = requestAnimationFrame(update);
    return () => cancelAnimationFrame(frame);
  }, [active, formatted, value]);

  return <><span className="sr-only">{formatted}</span><span aria-hidden="true" ref={ref}>{formatted}</span></>;
}
