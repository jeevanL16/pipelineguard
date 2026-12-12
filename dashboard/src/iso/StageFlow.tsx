import React, { useEffect, useRef, useState } from "react";
import {
  Braces, ChevronLeft, ChevronRight, CircleGauge, FileCode, GitBranch,
  ListChecks, ListEnd, Pause, Play, ScanLine, ShieldCheck,
} from "lucide-react";
import { Button } from "../ui/Button";
import { MOTION } from "../motion/motion";
import { useMotionInView } from "../motion/useMotionInView";

const objects = {
  file: FileCode, tree: GitBranch, gate: ShieldCheck, score: CircleGauge,
  record: ListEnd, action: ListChecks, scan: ScanLine, execution: Braces,
};

export interface SceneStage {
  id: string;
  title: string;
  caption: string;
  detail?: string;
  object: keyof typeof objects;
}

export function StageFlow({ name, label, stages, stopAt = stages.length - 1, trace = false, onSelect }: {
  name: string;
  label: string;
  stages: readonly SceneStage[];
  stopAt?: number;
  trace?: boolean;
  onSelect?: (id: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [reduced, setReduced] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [playing, setPlaying] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const diagram = useRef<HTMLOListElement>(null);
  const inView = useMotionInView(diagram);
  const advancing = playing && inView && !hovered && !focused && !reduced;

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
    if (!advancing) return;
    const timer = window.setTimeout(() => {
      const next = step + 1;
      setStep(next);
      if (next >= stopAt) setPlaying(false);
    }, MOTION.packetTravelMs);
    return () => window.clearTimeout(timer);
  }, [advancing, step, stopAt]);

  function select(index: number) {
    setPlaying(false);
    setStep(index);
    onSelect?.(stages[index].id);
  }

  return (
    <figure className="pg-scene" data-scene={name}>
      <div className="pg-scene-toolbar" role="group" aria-label={`${label} controls`}>
        <span className="pg-label-md pg-muted">Stage {step + 1} of {stages.length}</span>
        <div>
          <Button variant="ghost" size="compact" disabled={step === 0} aria-label="Previous stage" onClick={() => select(step - 1)}>
            <ChevronLeft size={16} aria-hidden="true" />
          </Button>
          <Button variant="secondary" size="compact" disabled={reduced} onClick={() => {
            if (!playing && step >= stopAt) setStep(0);
            setPlaying(!playing);
          }}>
            {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
            {playing ? "Pause" : "Play"}
          </Button>
          <Button variant="ghost" size="compact" disabled={step === stages.length - 1} aria-label="Next stage" onClick={() => select(step + 1)}>
            <ChevronRight size={16} aria-hidden="true" />
          </Button>
        </div>
      </div>
      <ol ref={diagram} className="pg-stage-flow" aria-label={`${label} stages`} data-playing={advancing}
        onPointerEnter={(event) => { if (event.pointerType !== "touch") setHovered(true); }}
        onPointerLeave={() => setHovered(false)} onFocus={() => setFocused(true)}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
        }}>
        {stages.map((stage, index) => {
          const ObjectIcon = objects[stage.object];
          return <li key={stage.id}>
            <button type="button" aria-pressed={index === step} data-traced={trace && index < 4}
              onClick={() => select(index)}>
              <span className="pg-stage-object" aria-hidden="true"><ObjectIcon size={28} strokeWidth={1.5} /></span>
              <strong>{stage.title}</strong>
              <span className="pg-stage-caption">{stage.caption}</span>
              {stage.detail && <span className="pg-stage-detail">{stage.detail}</span>}
            </button>
          </li>;
        })}
      </ol>
    </figure>
  );
}
