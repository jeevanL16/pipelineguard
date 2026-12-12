import { useEffect, useState, type RefObject } from "react";
import { isMotionPaused } from "./motion";

export function useMotionInView(ref: RefObject<Element | null>) {
  const [canAnimate, setCanAnimate] = useState(false);

  useEffect(() => {
    const target = ref.current;
    if (!target) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    let visible = typeof IntersectionObserver === "undefined";
    const update = () => setCanAnimate(visible && !document.hidden && !preference.matches && !isMotionPaused());
    const observer = typeof IntersectionObserver === "undefined"
      ? null
      : new IntersectionObserver(([entry]) => {
          visible = entry.isIntersecting;
          update();
        });
    observer?.observe(target);
    document.addEventListener("visibilitychange", update);
    document.addEventListener("pg-motion-change", update);
    preference.addEventListener("change", update);
    update();
    return () => {
      observer?.disconnect();
      document.removeEventListener("visibilitychange", update);
      document.removeEventListener("pg-motion-change", update);
      preference.removeEventListener("change", update);
    };
  }, [ref]);

  return canAnimate;
}
