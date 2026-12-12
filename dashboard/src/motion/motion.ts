/**
 * Motion timing and easing tokens mirrored directly from DESIGN.md.
 * Never hard-code motion durations inside individual components.
 */
export const MOTION = {
  stateChange: { duration: 0.12, ease: [0, 0, 0.2, 1] as const },
  surfaceEnter: { duration: 0.32, ease: [0.2, 0, 0, 1] as const },
  surfaceExit: { duration: 0.2, ease: [0.3, 0, 1, 1] as const },
  rowFlashMs: 600,
  scanLineMs: 70,
  diffSwapMs: 200,
  sealStamp: { duration: 0.24, ease: [0.2, 0, 0, 1] as const },
  viewChange: { duration: 0.2, ease: [0.42, 0, 0.58, 1] as const },
  packetTravelMs: 1800,
  counterMs: 600,
} as const;

export function isMotionPaused(): boolean {
  return typeof document !== "undefined" && document.documentElement.hasAttribute("data-motion-paused");
}

export function setMotionPaused(paused: boolean): void {
  document.documentElement.toggleAttribute("data-motion-paused", paused);
  try { localStorage.setItem("pg-motion-paused", String(paused)); } catch { /* storage unavailable */ }
  document.dispatchEvent(new Event("pg-motion-change"));
}

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Progressive-enhancement wrapper around document.startViewTransition.
 * Falls back synchronously when unsupported or when reduced motion is preferred.
 */
export function runViewTransition(update: () => void): void {
  if (
    typeof document !== "undefined" &&
    "startViewTransition" in document &&
    typeof document.startViewTransition === "function" &&
    !prefersReducedMotion() && !isMotionPaused() && !document.hidden
  ) {
    document.startViewTransition(update);
  } else {
    update();
  }
}
