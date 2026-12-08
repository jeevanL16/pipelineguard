import React from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CI_GATE_THRESHOLD } from "../../rules/analyzer";

export function RiskTrendChart({ data }: { data: { day: string; risk: number }[] }) {
  return (
    <div className="h-[220px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 12, right: 20, left: -16, bottom: 0 }}>
          <CartesianGrid stroke="var(--pg-line)" vertical={false} />
          <XAxis
            dataKey="day"
            stroke="var(--pg-text-muted)"
            fontSize={12}
            tickLine={false}
            axisLine={{ stroke: "var(--pg-line)" }}
          />
          <YAxis
            domain={[0, 100]}
            stroke="var(--pg-text-muted)"
            fontSize={12}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: "var(--pg-panel)",
              borderColor: "var(--pg-line-strong)",
              borderRadius: "8px",
              color: "var(--pg-text)",
              fontSize: "13px",
            }}
          />
          <ReferenceLine
            y={CI_GATE_THRESHOLD}
            stroke="var(--pg-high)"
            strokeDasharray="4 4"
            label={{
              value: `Gate ${CI_GATE_THRESHOLD}`,
              position: "insideTopRight",
              fill: "var(--pg-high)",
              fontSize: 12,
            }}
          />
          <Line
            type="monotone"
            dataKey="risk"
            name="Mean risk"
            stroke="var(--pg-primary)"
            strokeWidth={2}
            dot={{ r: 3, fill: "var(--pg-primary)" }}
            activeDot={{ r: 5 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
