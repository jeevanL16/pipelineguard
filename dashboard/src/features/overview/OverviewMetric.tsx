import React from "react";
import { CountUp } from "../../ui/CountUp";

export function OverviewMetric({ label, value }: { label: string; value: number | null }) {
  return <div className="pg-kpi">
    <dt>{label}</dt>
    <dd className="pg-kpi-value">{value === null ? "—" : <CountUp value={value} />}</dd>
  </div>;
}
