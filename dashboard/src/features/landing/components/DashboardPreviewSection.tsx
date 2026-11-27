import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import { useTheme } from "../../../app/theme";
import { Button, Panel } from "../../../ui";

interface HotspotSpec {
  id: "queue" | "drawer" | "audit";
  title: string;
  detail: string;
  /** Percentage offsets strictly inside whitespace gaps so pins never cover screenshot text */
  leftPct: number;
  topPct: number;
  calloutAlign: "right" | "left";
}

const HOTSPOTS: readonly HotspotSpec[] = [
  {
    id: "queue",
    title: "Ranked queue",
    detail:
      "Open findings sorted strictly by severity first, then oldest age, so engineers see what needs triage next.",
    leftPct: 55.5,
    topPct: 15.2,
    calloutAlign: "right",
  },
  {
    id: "drawer",
    title: "Evidence drawer",
    detail:
      "Selecting any finding opens its YAML lines in severity tint alongside remediation steps and undoable status controls.",
    leftPct: 13.0,
    topPct: 19.2,
    calloutAlign: "left",
  },
  {
    id: "audit",
    title: "Audit log",
    detail:
      "Every triage status change appends an audit record with previous status, new status, actor, and timestamp.",
    leftPct: 14.5,
    topPct: 70.2,
    calloutAlign: "left",
  },
];

export function DashboardPreviewSection() {
  const { resolvedTheme } = useTheme();
  const [activeId, setActiveId] = useState<HotspotSpec["id"] | null>(null);
  const themeSuffix = resolvedTheme === "light" ? "light" : "dark";
  const current = HOTSPOTS.find((h) => h.id === activeId) ?? null;

  return (
    <section id="preview" className="max-w-[1200px] mx-auto px-4 sm:px-6 space-y-6 scroll-mt-20">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="max-w-[40rem] space-y-2">
          <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
            Built for daily triage
          </h2>
          <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
            Hover or focus a marker to inspect the workflow from ranked queue to audit ledger.
          </p>
        </div>

        <NavLink to="/app" className="no-underline">
          <Button variant="secondary" size="compact">
            Open live dashboard
          </Button>
        </NavLink>
      </div>

      <Panel padding="none" className="overflow-hidden border border-[var(--pg-line)] bg-[var(--pg-panel)]">
        <div className="relative">
          <img
            src={`/images/preview/overview-${themeSuffix}-1x.webp`}
            srcSet={`/images/preview/overview-${themeSuffix}-1x.webp 1x, /images/preview/overview-${themeSuffix}-2x.webp 2x`}
            alt={`PipelineGuard ${themeSuffix} theme operational console overview showing ranked queue, severity posture, risk chart, and audit navigation`}
            loading="lazy"
            className="block w-full h-auto"
          />

          {/* Three 20px verdigris rings placed strictly in whitespace margins */}
          {HOTSPOTS.map((spot) => {
            const isOpen = activeId === spot.id;
            return (
              <div
                key={spot.id}
                className="hidden sm:block absolute -translate-x-1/2 -translate-y-1/2 z-10"
                style={{ left: `${spot.leftPct}%`, top: `${spot.topPct}%` }}
                onMouseEnter={() => setActiveId(spot.id)}
                onMouseLeave={() => setActiveId((prev) => (prev === spot.id ? null : prev))}
              >
                <button
                  type="button"
                  aria-label={spot.title}
                  aria-expanded={isOpen}
                  data-hotspot={spot.id}
                  onFocus={() => setActiveId(spot.id)}
                  onBlur={() => setActiveId((prev) => (prev === spot.id ? null : prev))}
                  onClick={() => setActiveId((prev) => (prev === spot.id ? null : spot.id))}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") setActiveId(null);
                  }}
                  className="w-5 h-5 rounded-full border-2 border-[var(--pg-primary)] bg-[var(--pg-canvas)]/90 flex items-center justify-center cursor-pointer transition-transform duration-120 hover:scale-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--pg-primary)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--pg-canvas)]"
                >
                  <span
                    aria-hidden="true"
                    className={`w-1.5 h-1.5 rounded-full ${
                      isOpen ? "bg-[var(--pg-primary)]" : "bg-[var(--pg-primary)]/75"
                    }`}
                  />
                </button>

                {isOpen && (
                  <div
                    role="status"
                    className={`absolute top-7 w-64 p-3 rounded-[8px] border border-[var(--pg-line-strong)] bg-[var(--pg-panel)] text-left pointer-events-none shadow-[var(--pg-overlay-shadow)] ${
                      spot.calloutAlign === "right" ? "right-0" : "left-0"
                    }`}
                  >
                    <div className="pg-label-md font-semibold text-[var(--pg-text)]">
                      {spot.title}
                    </div>
                    <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-1">
                      {spot.detail}
                    </p>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Accessible compact controls for touch / narrow (<640px) screens */}
        <div className="sm:hidden p-3 border-t border-[var(--pg-line)] space-y-2 bg-[var(--pg-canvas)]">
          <div className="flex flex-wrap gap-1.5">
            {HOTSPOTS.map((spot) => {
              const selected = (current?.id ?? "queue") === spot.id;
              return (
                <button
                  key={spot.id}
                  type="button"
                  onClick={() => setActiveId(spot.id)}
                  className={`h-8 px-2.5 rounded-[8px] pg-label-sm border cursor-pointer ${
                    selected
                      ? "border-[var(--pg-primary)] bg-[var(--pg-raised)] text-[var(--pg-primary)]"
                      : "border-[var(--pg-line)] bg-[var(--pg-panel)] text-[var(--pg-text-muted)]"
                  }`}
                >
                  {spot.title}
                </button>
              );
            })}
          </div>
          <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
            <span className="font-medium text-[var(--pg-text)]">
              {(current ?? HOTSPOTS[0]).title}:
            </span>{" "}
            {(current ?? HOTSPOTS[0]).detail}
          </p>
        </div>
      </Panel>
    </section>
  );
}
