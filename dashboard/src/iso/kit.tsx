import React from "react";

export const ISO_UNIT = 56;

export interface IsoTones {
  top: string;
  left: string;
  right: string;
  stroke?: string;
}

export type IsoToneKind =
  | "panel"
  | "neutral"
  | "primary"
  | "critical"
  | "high"
  | "medium"
  | "low"
  | "notchIdle";

function mixTones(cssVar: string, stroke = "var(--pg-line-strong)"): IsoTones {
  return {
    top: cssVar,
    left: `color-mix(in srgb, ${cssVar}, #000 15%)`,
    right: `color-mix(in srgb, ${cssVar}, #000 30%)`,
    stroke,
  };
}

export const ISO_TONES: Record<IsoToneKind, IsoTones> = {
  panel: {
    top: "var(--pg-iso-top)",
    left: "var(--pg-iso-left)",
    right: "var(--pg-iso-right)",
    stroke: "var(--pg-line-strong)",
  },
  neutral: {
    top: "var(--pg-iso-packet-top)",
    left: "var(--pg-iso-packet-left)",
    right: "var(--pg-iso-packet-right)",
    stroke: "var(--pg-line-strong)",
  },
  primary: mixTones("var(--pg-primary)", "var(--pg-line-strong)"),
  critical: mixTones("var(--pg-critical)", "var(--pg-line-strong)"),
  high: mixTones("var(--pg-high)", "var(--pg-line-strong)"),
  medium: mixTones("var(--pg-medium)", "var(--pg-line-strong)"),
  low: mixTones("var(--pg-low)", "var(--pg-line-strong)"),
  notchIdle: {
    top: "var(--pg-iso-notch-top)",
    left: "var(--pg-iso-notch-left)",
    right: "var(--pg-iso-notch-right)",
    stroke: "var(--pg-line-strong)",
  },
};

/** 2:1 isometric projection matching dashboard/design/reference/architecture-reference.py */
export function projectIso(
  a: number,
  b: number,
  z = 0,
  unit = ISO_UNIT
): readonly [number, number] {
  return [(a - b) * unit, ((a + b) * unit) / 2 - z] as const;
}

export function pointsToString(pts: ReadonlyArray<readonly [number, number]>): string {
  return pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
}

/** Deterministic painter's sort key along isometric diagonal axis a + b */
export function sortPainterItems<T extends { depth: number }>(items: readonly T[]): T[] {
  return [...items].sort((x, y) => x.depth - y.depth);
}

export interface IsoBoxProps {
  a0: number;
  a1: number;
  b0: number;
  b1: number;
  z0: number;
  z1: number;
  tones: IsoTones;
  unit?: number;
  opacity?: number;
}

/**
 * Draws an axis-aligned 3-face isometric box: left (at b1), right (at a1), top (at z1).
 */
export function IsoBox({
  a0,
  a1,
  b0,
  b1,
  z0,
  z1,
  tones,
  unit = ISO_UNIT,
  opacity = 1,
}: IsoBoxProps) {
  const stroke = tones.stroke ?? "var(--pg-line-strong)";
  const leftFace = [
    projectIso(a0, b1, z0, unit),
    projectIso(a1, b1, z0, unit),
    projectIso(a1, b1, z1, unit),
    projectIso(a0, b1, z1, unit),
  ];
  const rightFace = [
    projectIso(a1, b0, z0, unit),
    projectIso(a1, b1, z0, unit),
    projectIso(a1, b1, z1, unit),
    projectIso(a1, b0, z1, unit),
  ];
  const topFace = [
    projectIso(a0, b0, z1, unit),
    projectIso(a1, b0, z1, unit),
    projectIso(a1, b1, z1, unit),
    projectIso(a0, b1, z1, unit),
  ];

  return (
    <g opacity={opacity}>
      <polygon
        points={pointsToString(leftFace)}
        fill={tones.left}
        stroke={stroke}
        strokeWidth={1}
        strokeLinejoin="round"
      />
      <polygon
        points={pointsToString(rightFace)}
        fill={tones.right}
        stroke={stroke}
        strokeWidth={1}
        strokeLinejoin="round"
      />
      <polygon
        points={pointsToString(topFace)}
        fill={tones.top}
        stroke={stroke}
        strokeWidth={1}
        strokeLinejoin="round"
      />
    </g>
  );
}

/**
 * Flat hard-edged contact polygon at 7% ink opacity under ground plates (DESIGN.md Elevation amendment).
 */
export function IsoContactShadow({
  a0,
  a1,
  b0,
  b1,
  offset = 0.5,
  unit = ISO_UNIT,
}: {
  a0: number;
  a1: number;
  b0: number;
  b1: number;
  offset?: number;
  unit?: number;
}) {
  const pts = [
    projectIso(a0 + offset, b0 + offset, 0, unit),
    projectIso(a1 + offset, b0 + offset, 0, unit),
    projectIso(a1 + offset, b1 + offset, 0, unit),
    projectIso(a0 + offset, b1 + offset, 0, unit),
  ];
  return <polygon points={pointsToString(pts)} fill="var(--pg-text)" opacity={0.07} />;
}

export interface IsoLabelCardProps {
  id: string;
  anchorX: number;
  anchorY: number;
  title: string;
  line1: string;
  line2: string;
  width?: number;
  height?: number;
  offsetX?: number;
  offsetY?: number;
  selected?: boolean;
  onSelect?: () => void;
  onHover?: (hovered: boolean) => void;
}

export function IsoLabelCard({
  id,
  anchorX,
  anchorY,
  title,
  line1,
  line2,
  width = 174,
  height = 62,
  offsetX = 0,
  offsetY = -63,
  selected = false,
  onSelect,
  onHover,
}: IsoLabelCardProps) {
  const cx = anchorX + offsetX;
  const cy = anchorY + offsetY;
  const rx = cx - width / 2;
  const ry = cy - height / 2;
  const interactiveProps = onSelect
    ? {
        role: "button" as const,
        tabIndex: 0,
        "aria-pressed": selected,
        "aria-label": `${title}: ${line1} ${line2}`,
        onClick: onSelect,
        onKeyDown: (e: React.KeyboardEvent) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onSelect();
          }
        },
        onMouseEnter: () => onHover?.(true),
        onMouseLeave: () => onHover?.(false),
        onFocus: () => onHover?.(true),
        onBlur: () => onHover?.(false),
        style: { cursor: "pointer" } as React.CSSProperties,
      }
    : {};

  return (
    <g>
      <line
        x1={anchorX.toFixed(1)}
        y1={(ry + height).toFixed(1)}
        x2={anchorX.toFixed(1)}
        y2={(anchorY - 3).toFixed(1)}
        stroke={selected ? "var(--pg-primary)" : "var(--pg-line-strong)"}
        strokeWidth={selected ? 1.5 : 1}
      />
      <g
        data-label={id}
        transform={`translate(${rx.toFixed(1)}, ${ry.toFixed(1)})`}
        className="focus:outline-none"
        {...interactiveProps}
      >
        <rect
          width={width}
          height={height}
          rx={8}
          fill={selected ? "var(--pg-raised)" : "var(--pg-panel)"}
          stroke={selected ? "var(--pg-primary)" : "var(--pg-line-strong)"}
          strokeWidth={selected ? 1.5 : 1}
        />
        <text
          x={10}
          y={21}
          fontFamily="var(--pg-font-sans)"
          fontSize={16}
          fontWeight={600}
          fill="var(--pg-text)"
        >
          {title}
        </text>
        <text
          x={10}
          y={39}
          fontFamily="var(--pg-font-sans)"
          fontSize={14.5}
          fontWeight={400}
          fill="var(--pg-text-muted)"
        >
          {line1}
        </text>
        <text
          x={10}
          y={55}
          fontFamily="var(--pg-font-sans)"
          fontSize={14.5}
          fontWeight={400}
          fill="var(--pg-text-muted)"
        >
          {line2}
        </text>
      </g>
    </g>
  );
}
