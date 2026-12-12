import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import { useTheme } from "../../../app/theme";
import { Panel } from "../../../ui";
import { buttonClasses } from "../../../ui/Button";

interface PreviewTopic {
  id: "queue" | "drawer" | "audit";
  title: string;
  detail: string;
}

const PREVIEW_TOPICS: readonly PreviewTopic[] = [
  {
    id: "queue",
    title: "Ranked queue",
    detail:
      "Open findings sorted strictly by severity first, then oldest age, so engineers see what needs triage next.",
  },
  {
    id: "drawer",
    title: "Evidence drawer",
    detail:
      "Selecting any finding opens its YAML lines in severity tint alongside remediation steps and undoable status controls.",
  },
  {
    id: "audit",
    title: "Audit log",
    detail:
      "Every triage status change appends an audit record with previous status, new status, actor, and timestamp.",
  },
];

export function DashboardPreviewSection() {
  const { resolvedTheme } = useTheme();
  const [activeId, setActiveId] = useState<PreviewTopic["id"]>("queue");
  const themeSuffix = resolvedTheme === "light" ? "light" : "dark";
  const current = PREVIEW_TOPICS.find((topic) => topic.id === activeId) ?? PREVIEW_TOPICS[0];

  return (
    <section id="preview" className="pg-container space-y-6 scroll-mt-20">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="max-w-[40rem] space-y-2">
          <h2 className="pg-headline-lg text-[var(--pg-text)] m-0">
            Built for daily triage
          </h2>
          <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
            Sample console with recorded gate decisions and findings ready for triage.
          </p>
        </div>

        <NavLink to="/app" className={buttonClasses("secondary", "compact")}>
          Open live dashboard
        </NavLink>
      </div>

      <Panel padding="none" className="overflow-hidden border border-[var(--pg-line)] bg-[var(--pg-panel)]">
        <img
          src={`/images/preview/overview-${themeSuffix}-1x.webp`}
          srcSet={`/images/preview/overview-${themeSuffix}-1x.webp 1x, /images/preview/overview-${themeSuffix}-2x.webp 2x`}
          alt="Sample PipelineGuard console showing pipeline gate scores, commit SHAs, and a ranked finding"
          width={1200}
          height={760}
          loading="lazy"
          className="block w-full h-auto"
        />
        <div className="p-3 border-t border-[var(--pg-line)] space-y-2">
          <div role="group" aria-label="Console preview details" className="flex flex-wrap gap-1.5">
            {PREVIEW_TOPICS.map((topic) => (
              <button
                key={topic.id}
                type="button"
                onClick={() => setActiveId(topic.id)}
                aria-pressed={current.id === topic.id}
                className={`min-h-11 px-2.5 rounded-[var(--pg-radius-sm)] pg-label-sm border cursor-pointer ${
                  current.id === topic.id
                    ? "border-[var(--pg-primary)] bg-[var(--pg-raised)] text-[var(--pg-primary)]"
                    : "border-[var(--pg-line)] text-[var(--pg-text-muted)]"
                }`}
              >
                {topic.title}
              </button>
            ))}
          </div>
          <p className="pg-body-sm pg-muted" aria-live="polite">{current.detail}</p>
        </div>
      </Panel>
    </section>
  );
}
