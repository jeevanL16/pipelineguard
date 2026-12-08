import React, { useEffect, useId, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { Button } from "../ui/Button";
import { MOTION } from "../motion/motion";
import { useMotionInView } from "../motion/useMotionInView";
import { ISO_TONES, IsoBox, projectIso, type IsoToneKind } from "./kit";

const SLOT = 164;
const MARGIN = 20;
const FLOOR_Y = 190;
const LABEL_WIDTH = 148;
const LABEL_TOP = 16;
const LABEL_HEIGHT = 60;
const GATE_TOP = 70;
const MODULE_TOP = 43;

export interface SceneStage {
  id: string;
  title: string;
  caption: string;
  detail: string;
  legend?: string;
  gate?: boolean;
  tone?: IsoToneKind;
}

export function IsometricScene({ name, label, stages, stopAt = stages.length - 1, autoPlay = false, onSelect }: {
  name: string;
  label: string;
  stages: readonly SceneStage[];
  stopAt?: number;
  autoPlay?: boolean;
  onSelect?: (id: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [reduced, setReduced] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [playing, setPlaying] = useState(autoPlay && !reduced);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const svgRef = useRef<SVGSVGElement>(null);
  const packet = useRef<SVGGElement>(null);
  const animation = useRef<Animation | null>(null);
  const canAnimate = useMotionInView(svgRef);
  const shadowId = useId().replace(/:/g, "");
  const width = MARGIN * 2 + stages.length * SLOT;
  const center = (index: number) => MARGIN + SLOT * (index + .5);

  useEffect(() => {
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => {
      setReduced(preference.matches);
      if (preference.matches) setPlaying(false);
    };
    preference.addEventListener("change", update);
    return () => preference.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    const element = packet.current;
    if (!element || reduced || step >= stopAt || typeof element.animate !== "function") return;
    const movement = element.animate([{ transform: "none" }, { transform: `translateX(${SLOT}px)` }], {
      duration: MOTION.packetTravelMs,
      easing: "cubic-bezier(.4, 0, .2, 1)",
      fill: "forwards",
    });
    movement.pause();
    movement.onfinish = () => {
      if (step + 1 >= stopAt) setPlaying(false);
      setStep(step + 1);
    };
    animation.current = movement;
    return () => {
      movement.onfinish = null;
      movement.cancel();
      animation.current = null;
    };
  }, [reduced, step, stopAt]);

  const advancing = playing && canAnimate && !hovered && !focused && !reduced;
  useEffect(() => {
    const movement = animation.current;
    if (advancing) movement?.play();
    else movement?.pause();
  }, [advancing, step, stopAt]);

  const select = (index: number) => {
    setPlaying(false);
    setStep(index);
    if (animation.current) animation.current.currentTime = 0;
    onSelect?.(stages[index].id);
  };

  const togglePlayback = () => {
    if (!playing && step >= stopAt) setStep(0);
    setPlaying(!playing);
  };

  return (
    <figure className="pg-scene" data-scene={name}>
      <div className="pg-scene-toolbar" role="group" aria-label={`${label} controls`}>
        <span className="pg-label-md pg-muted">
          Stage {step + 1} of {stages.length}
        </span>
        <div>
          <Button variant="ghost" size="compact" disabled={step === 0}
            aria-label="Previous stage" onClick={() => select(step - 1)}>
            <ChevronLeft size={16} strokeWidth={1.5} aria-hidden="true" />
          </Button>
          <Button variant="secondary" size="compact" disabled={reduced}
            onClick={togglePlayback}>
            {playing ? <Pause size={16} strokeWidth={1.5} aria-hidden="true" /> : <Play size={16} strokeWidth={1.5} aria-hidden="true" />}
            {playing ? "Pause" : "Play"}
          </Button>
          <Button variant="ghost" size="compact" disabled={step >= stages.length - 1}
            aria-label="Next stage" onClick={() => select(step + 1)}>
            <ChevronRight size={16} strokeWidth={1.5} aria-hidden="true" />
          </Button>
        </div>
      </div>
      <svg ref={svgRef} role="group" aria-label={label} data-iso-scene={name}
        data-playing={advancing} viewBox={`0 0 ${width} 246`}
        onPointerEnter={(event) => { if (event.pointerType !== "touch") setHovered(true); }}
        onPointerLeave={() => setHovered(false)}
        onFocus={() => setFocused(true)} onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
        }}>
        <defs>
          <radialGradient id={shadowId}>
            <stop stopColor="var(--pg-text)" stopOpacity=".16" />
            <stop offset="1" stopColor="var(--pg-text)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <line x1={center(0)} y1={FLOOR_Y} x2={center(stages.length - 1)} y2={FLOOR_Y}
          stroke="var(--pg-iso-rail)" strokeWidth="5" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        {stages.map((stage, index) => {
          const active = index === step;
          const tone = { ...ISO_TONES.panel, stroke: active ? "var(--pg-primary)" : "var(--pg-line-strong)" };
          const gate = stage.gate !== false;
          return (
            <g key={stage.id} data-scene-geometry={stage.id} transform={`translate(${center(index)}, ${FLOOR_Y})`}
              opacity={active ? 1 : index > stopAt ? .4 : .78}>
              <ellipse cx="2" cy="14" rx="63" ry="18" fill={`url(#${shadowId})`} />
              <IsoBox a0={-.64} a1={.64} b0={-.64} b1={.64} z0={0} z1={8} tones={tone} />
              {gate ? <>
                <IsoBox a0={-.14} a1={.14} b0={-.58} b1={-.4} z0={8} z1={GATE_TOP - 8} tones={tone} />
                <IsoBox a0={-.14} a1={.14} b0={.4} b1={.58} z0={8} z1={GATE_TOP - 8} tones={tone} />
                <IsoBox a0={-.14} a1={.14} b0={-.58} b1={.58} z0={GATE_TOP - 8} z1={GATE_TOP} tones={tone} />
              </> : <IsoBox a0={-.24} a1={.24} b0={-.28} b1={.28} z0={8} z1={MODULE_TOP} tones={tone} />}
            </g>
          );
        })}
        <g transform={`translate(${center(Math.min(step, stopAt))}, ${FLOOR_Y})`} aria-hidden="true">
          <g ref={packet}>
            <IsoBox a0={.23} a1={.43} b0={.18} b1={.38} z0={8} z1={22}
              tones={ISO_TONES[stages[Math.min(step, stopAt)].tone ?? "primary"]} />
          </g>
        </g>
        <g className="pg-scene-labels">
          {stages.map((stage, index) => {
            const [x, y] = projectIso(0, 0, stage.gate === false ? MODULE_TOP : GATE_TOP);
            const cx = center(index) + x;
            const cy = FLOOR_Y + y;
            const active = step === index;
            return (
              <g key={stage.id} role="button" tabIndex={0} aria-pressed={active}
                aria-label={[stage.title, stage.caption, stage.detail].filter(Boolean).join(" ")}
                data-label={stage.id} data-active={active}
                onClick={() => select(index)} onKeyDown={(event) => {
                  if (event.key === " " || event.key === "Enter") {
                    event.preventDefault();
                    select(index);
                  }
                }}>
                <line x1={cx} y1={LABEL_TOP + LABEL_HEIGHT} x2={cx} y2={cy} />
                <circle cx={cx} cy={cy} r={3} />
                <rect data-scene-callout x={cx - LABEL_WIDTH / 2} y={LABEL_TOP} width={LABEL_WIDTH} height={LABEL_HEIGHT} rx={8} />
                <text x={cx - LABEL_WIDTH / 2 + 10} y={37} className="pg-scene-label-title">{stage.title}{" "}</text>
                <text x={cx - LABEL_WIDTH / 2 + 10} y={54}>{stage.caption}{" "}</text>
                <text x={cx - LABEL_WIDTH / 2 + 10} y={69}>{stage.detail}</text>
              </g>
            );
          })}
        </g>
      </svg>
      <ol className="pg-scene-legend" aria-label={`${label} stages`}>
        {stages.map((stage, index) => (
          <li key={stage.id}>
            <button type="button" aria-pressed={index === step} onClick={() => select(index)}>
              <span className="pg-code-sm">{index + 1}</span>
              <span><strong>{stage.title}</strong><span>{stage.legend ?? `${stage.caption} ${stage.detail}`}</span></span>
            </button>
          </li>
        ))}
      </ol>
    </figure>
  );
}
