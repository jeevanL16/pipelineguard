import React from "react";
import { CountUp } from "../../ui/CountUp";

const DAY_MS = 86_400_000;

export function OverviewMetric({ label, dates, now }: {
  label: string;
  dates: readonly (string | null | undefined)[];
  now: number;
}) {
  const today = Math.floor(now / DAY_MS);
  const bins = Array<number>(14).fill(0);
  for (const createdAt of dates) {
    if (!createdAt) continue;
    const daysAgo = today - Math.floor(Date.parse(createdAt) / DAY_MS);
    if (daysAgo >= 0 && daysAgo < 14) bins[13 - daysAgo] += 1;
  }
  const recent = bins.slice(7);
  const added = recent.reduce((sum, n) => sum + n, 0);
  const previous = bins.slice(0, 7).reduce((sum, n) => sum + n, 0);
  const delta = added - previous;
  const high = Math.max(1, ...recent);
  const points = recent.map((count, i) => `${4 + 14 * i},${19 - (16 * count) / high}`).join(" ");
  return <div className="pg-panel pg-kpi">
    <dt>{label}</dt>
    <dd>
      <span className="pg-kpi-value"><CountUp value={dates.length} /></span>
      <svg viewBox="0 0 92 22" aria-hidden="true">
        <line x1="4" y1="19" x2="88" y2="19" stroke="var(--pg-line)" />
        <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
      <p className="pg-label-sm pg-muted" title="Change in new records versus the previous seven days">
        {delta > 0 ? "+" : ""}{delta} vs. prior week
      </p>
    </dd>
  </div>;
}
