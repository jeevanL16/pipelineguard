import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import { Skeleton } from "../../ui/Panel";

const Plot = lazy(() => import("./RiskTrendChart").then((module) => ({ default: module.RiskTrendChart })));

export function DeferredRiskTrend({ data }: { data: { day: string; risk: number }[] }) {
  const [visible, setVisible] = useState(false);
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!container.current) return;
    if (typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "120px" });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  const skeleton = <Skeleton height="220px" />;
  return <div ref={container}>{visible ? <Suspense fallback={skeleton}><Plot data={data} /></Suspense> : skeleton}</div>;
}
