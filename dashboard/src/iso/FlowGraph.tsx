import React, { useEffect, useId, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Pause, Play, Route } from "lucide-react";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { CodePanel } from "../ui/Panel";
import { CopyButton } from "../ui/CopyButton";
import { MOTION } from "../motion/motion";
import { useMotionInView } from "../motion/useMotionInView";
import type { SampleFinding, SampleScan } from "../generated/sampleData";

export type Payload =
  | { kind: "source"; path: string; line?: number | null }
  | { kind: "parse"; jobs: SampleScan["jobs"] }
  | { kind: "detect"; findings: SampleFinding[] }
  | { kind: "score"; value: number; threshold: number }
  | { kind: "record"; digest: string }
  | { kind: "decision"; status: "pass" | "block" | "neutral"; label: string; note: string }
  | { kind: "execution"; title: string; context: string };

export interface FlowNode {
  id: string;
  title: string;
  summary: string;
  payload: Payload;
  onArrival?: Payload;
  detail: string;
}

export interface FlowSpec {
  id: string;
  label: string;
  nodes: readonly FlowNode[];
  edges: readonly { from: string; to: string }[];
  terminalId?: string;
  evidence: { file: string; snippet: string; diff: string[] };
}

type Point = [number, number];
type LayoutEdge = { id: string; from: string; to: string; start: Point; end: Point; path: string };

function connector(start: Point, end: Point, vertical: boolean): string {
  const [a, b] = vertical ? [start[1], start[0]] : start;
  const [c, d] = vertical ? [end[1], end[0]] : end;
  const middle = (a + c) / 2;
  const radius = Math.min(6, Math.abs(d - b) / 2, (c - a) / 2);
  const sign = Math.sign(d - b);
  const point = (x: number, y: number) => vertical ? `${y} ${x}` : `${x} ${y}`;
  return `M${point(a, b)} L${point(middle - radius, b)} Q${point(middle, b)} ${point(middle, b + radius * sign)} L${point(middle, d - radius * sign)} Q${point(middle, d)} ${point(middle + radius, d)} L${point(c, d)}`;
}

export function FlowGraph({ spec }: { spec: FlowSpec }) {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [trace, setTrace] = useState(false);
  const [reduced, setReduced] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [inspecting, setInspecting] = useState(false);
  const [visited, setVisited] = useState<string[]>([]);
  const [edges, setEdges] = useState<LayoutEdge[]>([]);
  const figures = useRef<HTMLElement>(null);
  const graph = useRef<HTMLOListElement>(null);
  const marker = useRef<SVGCircleElement>(null);
  const paths = useRef(new Map<string, SVGPathElement>());
  const animation = useRef<Animation | null>(null);
  const detailId = useId();
  const inView = useMotionInView(figures);
  const terminal = spec.terminalId ? spec.nodes.findIndex((node) => node.id === spec.terminalId) : spec.nodes.length - 1;
  const activeNode = spec.nodes[step];
  const packetNode = spec.nodes[Math.min(step, terminal)];
  const origin = edges.find((edge) => edge.to === packetNode.id)?.end ?? edges.find((edge) => edge.from === packetNode.id)?.start;
  const currentEdge = edges.find((edge) => edge.from === packetNode.id);
  const moving = playing && inView && !inspecting && !reduced && step < terminal;

  useEffect(() => {
    const grid = graph.current;
    if (!grid) return;
    const media = window.matchMedia("(max-width: 768px)");
    const measure = () => {
      const board = grid.getBoundingClientRect();
      const bounds = new Map(Array.from(grid.children, (child) => [
        (child as HTMLElement).dataset.node, child.getBoundingClientRect(),
      ]));
      setEdges(spec.edges.flatMap(({ from, to }) => {
        const first = bounds.get(from);
        const second = bounds.get(to);
        if (!first || !second) return [];
        const start: Point = media.matches
          ? [first.left - board.left + first.width / 2 + 8, first.bottom - board.top]
          : [first.right - board.left, first.top - board.top + first.height / 2 + 7];
        const end: Point = media.matches
          ? [second.left - board.left + second.width / 2 - 8, second.top - board.top]
          : [second.left - board.left, second.top - board.top + second.height / 2 - 7];
        return [{ id: `${from}:${to}`, from, to, start, end, path: connector(start, end, media.matches) }];
      }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(grid);
    for (const child of grid.children) observer.observe(child);
    media.addEventListener("change", measure);
    return () => { observer.disconnect(); media.removeEventListener("change", measure); };
  }, [spec]);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => { setReduced(media.matches); if (media.matches) setPlaying(false); };
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    setVisited((previous) => previous.includes(activeNode.id) ? previous : [...previous, activeNode.id]);
  }, [activeNode.id]);

  useEffect(() => {
    if (!playing || step >= terminal || !currentEdge) return;
    const edge = paths.current.get(currentEdge.id);
    const packet = marker.current;
    if (!edge || !packet?.animate || typeof edge.getTotalLength !== "function") return;
    const length = edge.getTotalLength();
    const frames = Array.from({ length: 19 }, (_, index) => {
      const point = edge.getPointAtLength(length * index / 18);
      return { transform: `translate(${point.x}px,${point.y}px)` };
    });
    const travel = packet.animate(frames, { duration: MOTION.packetTravelMs, fill: "both" });
    travel.pause();
    travel.onfinish = () => {
      const next = spec.nodes.findIndex((node) => node.id === currentEdge.to);
      if (next >= 0) setStep(next);
      if (next < 0 || next >= terminal) setPlaying(false);
    };
    animation.current = travel;
    return () => { travel.onfinish = null; travel.cancel(); animation.current = null; };
  }, [currentEdge, playing, spec, step, terminal]);

  useEffect(() => {
    if (animation.current) {
      if (moving) animation.current.play();
      else animation.current.pause();
      return;
    }
    if (!moving) return;
    const timer = window.setTimeout(() => {
      if (step + 1 >= terminal) setPlaying(false);
      setStep(step + 1);
    }, MOTION.packetTravelMs);
    return () => window.clearTimeout(timer);
  }, [currentEdge, moving, step, terminal]);

  function select(next: number, focus = false) {
    const index = Math.max(0, Math.min(spec.nodes.length - 1, next));
    setPlaying(false);
    setStep(index);
    if (focus) graph.current?.querySelectorAll("button")[index]?.focus();
  }

  const diffCode = spec.evidence.diff.join("\n");
  const diffAnnotations = Object.fromEntries(spec.evidence.diff.flatMap((line, index) =>
    /^[+-](?![+-])/.test(line) ? [[index + 1, { diff: line.startsWith("+") ? "added" as const : "removed" as const }]] : []));

  return <figure ref={figures} className="pg-flow" data-scene={spec.id} data-motion-scope>
    <figcaption className="sr-only">{spec.label}. Stages in order: {spec.nodes.map((node) => node.title).join(", ")}.</figcaption>
    <div className="pg-flow-controls" role="group" aria-label={`${spec.label} controls`}>
      <div className="pg-flow-actions">
        <Button variant="secondary" size="compact" disabled={reduced} onClick={() => {
          if (!playing && step >= terminal) setStep(0);
          setPlaying(!playing);
        }}>
          {playing ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}{playing ? "Pause" : "Play"}
        </Button>
        <Button variant="ghost" size="compact" disabled={step === 0} aria-label="Previous stage" onClick={() => select(step - 1)}>
          <ArrowLeft size={16} aria-hidden="true" />
        </Button>
        <Button variant="ghost" size="compact" disabled={step === spec.nodes.length - 1} aria-label="Next stage" onClick={() => select(step + 1)}>
          <ArrowRight size={16} aria-hidden="true" />
        </Button>
      </div>
      <div className="pg-flow-scrubber">
        <input type="range" min={0} max={spec.nodes.length - 1} value={step} aria-label="Scrub stages"
          aria-valuetext={activeNode.title} onChange={(event) => select(event.currentTarget.valueAsNumber)} />
        <div aria-hidden="true">{spec.nodes.map((node) => <span key={node.id} />)}</div>
      </div>
      <Button variant={trace ? "secondary" : "ghost"} size="compact" aria-pressed={trace} onClick={() => setTrace(!trace)}>
        <Route size={15} aria-hidden="true" />Trace a finding
      </Button>
      <span className="pg-flow-status pg-label-sm pg-muted" role="status">Stage {step + 1} of {spec.nodes.length}: {activeNode.title}</span>
    </div>
    <div className="pg-flow-map" data-playing={moving}>
      <svg className="pg-flow-edges" aria-hidden="true">
        {edges.map((edge) => <path key={edge.id} ref={(element) => {
          if (element) paths.current.set(edge.id, element);
          else paths.current.delete(edge.id);
        }} d={edge.path} data-complete={spec.nodes.findIndex((node) => node.id === edge.to) <= Math.min(step, terminal)} />)}
        {origin && <circle ref={marker} r="4" style={{ transform: `translate(${origin[0]}px,${origin[1]}px)` }} />}
      </svg>
      <ol ref={graph} className="pg-flow-nodes" aria-label={`${spec.label} stages`}
        style={{ "--pg-columns": spec.nodes.length } as React.CSSProperties}
        onFocus={() => setInspecting(true)}
        onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setInspecting(false); }}
        onPointerEnter={(event) => { if (event.pointerType !== "touch") setInspecting(true); }}
        onPointerLeave={(event) => { if (!event.currentTarget.contains(document.activeElement)) setInspecting(false); }}>
        {spec.nodes.map((node, index) => {
          const showOutcome = node.onArrival && visited.includes(node.id);
          const payload = showOutcome ? node.onArrival! : node.payload;
          return <li key={node.id} data-node={node.id}>
            <button type="button" className="pg-flow-node" aria-current={index === step ? "step" : undefined}
              aria-controls={detailId} data-arrived={visited.includes(node.id)} data-trace={trace && payload.kind === "detect"}
              data-outcome={payload.kind === "decision" ? payload.status : undefined}
              onClick={() => select(index)}
              onKeyDown={(event) => {
                const direction = ["ArrowDown", "ArrowRight"].includes(event.key) ? 1 :
                  ["ArrowUp", "ArrowLeft"].includes(event.key) ? -1 : 0;
                if (direction) { event.preventDefault(); select(index + direction, true); }
              }}>
              <strong>{node.title}</strong>
              <span className="pg-flow-summary">{node.summary}</span>
              <NodePayload payload={payload} />
            </button>
          </li>;
        })}
      </ol>
    </div>
    <div id={detailId} className="pg-flow-detail">
      <div className="space-y-1"><h3 className="pg-headline-sm">{activeNode.title}</h3>
        <p className="pg-body-sm pg-muted">{activeNode.detail}</p>
        <code className="pg-flow-snippet" title={spec.evidence.file}>{spec.evidence.snippet}</code>
        {activeNode.payload.kind === "record" && <CopyButton value={activeNode.payload.digest}
          label="Copy evidence SHA-256" text="Copy evidence SHA-256" />}
      </div>
      {trace && <div className="pg-flow-evidence">
        <CodePanel title={spec.evidence.file} regionLabel={`${spec.label} source ${spec.evidence.file}`} code={spec.evidence.snippet} wrap />
        <CodePanel title="Sample fix diff" regionLabel={`${spec.label} sample fix diff`}
          code={diffCode} lineAnnotations={diffAnnotations} wrap />
      </div>}
    </div>
  </figure>;
}

function NodePayload({ payload }: { payload: Payload }) {
  switch (payload.kind) {
    case "source":
      return <span className="pg-flow-payload pg-mono">
        <span>.github/</span><span className="pg-flow-indent">workflows/</span>
        <span className="pg-flow-branch">{payload.path.split("/").at(-1)}{payload.line ? `:${payload.line}` : ""}</span>
      </span>;
    case "parse":
      return <span className="pg-flow-payload">
        {payload.jobs.map((job) => <span key={job.id}><code>{job.id}</code>
          {job.steps.map((step, index) => <span key={index} className="pg-flow-branch">{step.label}</span>)}
        </span>)}
      </span>;
    case "detect":
      return <span className="pg-flow-payload pg-flow-rule-chips">
        {[...new Map(payload.findings.map((finding) => [finding.rule_id, finding])).values()].map((finding) =>
          <Badge key={finding.rule_id} severity={finding.severity} label={finding.rule_id} className="pg-mono" />)}
      </span>;
    case "score":
      return <span className="pg-flow-payload">
        <code>{payload.value}/100</code>
        <span className="pg-stage-gauge" aria-hidden="true"><i style={{ width: `${payload.value}%` }} /><b style={{ left: `${payload.threshold}%` }} /></span>
        <span>Gate at {payload.threshold}</span>
      </span>;
    case "record":
      return <span className="pg-flow-payload"><span>SHA-256 evidence</span>
        <span className="pg-hash pg-mono"><span className="sr-only">{payload.digest}</span>
          {Array.from(payload.digest.slice(0, 12), (char, index) =>
            <span key={index} aria-hidden="true" style={{ "--pg-order": index } as React.CSSProperties}>{char}</span>)}
        </span>
      </span>;
    case "decision":
      return <span className="pg-flow-payload">
        <Badge severity={payload.status === "block" ? "CRITICAL" : payload.status === "pass" ? "PASS" : "INFO"} label={payload.label} />
        <span>{payload.note}</span>
      </span>;
    case "execution":
      return <span className="pg-flow-payload"><code>{payload.title}</code><span>{payload.context}</span></span>;
  }
}
