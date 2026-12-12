import React, { useEffect, useState } from "react";
import { Button } from "../ui/Button";
import { Pause, Play } from "lucide-react";
import { isMotionPaused, setMotionPaused } from "./motion";

export function MotionControl({ compact = false }: { compact?: boolean }) {
  const [paused, setPaused] = useState(isMotionPaused);
  const label = paused ? "Resume animations" : "Pause animations";
  useEffect(() => {
    const sync = () => setPaused(isMotionPaused());
    document.addEventListener("pg-motion-change", sync);
    return () => document.removeEventListener("pg-motion-change", sync);
  }, []);
  const Icon = paused ? Play : Pause;
  return <Button variant="ghost" size="compact" aria-label={label} title={label}
    className={compact ? "pg-toolbar-icon gap-1.5 xl:px-2" : undefined}
    onClick={() => setMotionPaused(!paused)}>
    <Icon size={15} aria-hidden="true" /><span className={compact ? "hidden xl:inline" : undefined}>{label}</span>
  </Button>;
}

export function MotionRuntime() {
  useEffect(() => {
    const root = document.documentElement;
    const syncVisibility = () => root.toggleAttribute("data-motion-hidden", document.hidden);
    document.addEventListener("visibilitychange", syncVisibility);
    syncVisibility();
    try {
      if (localStorage.getItem("pg-motion-paused") === "true") setMotionPaused(true);
    } catch { /* storage unavailable */ }
    if (typeof IntersectionObserver === "undefined") {
      return () => document.removeEventListener("visibilitychange", syncVisibility);
    }

    const observed = new Set<Element>();
    const view = new IntersectionObserver((entries) => {
      for (const { target, isIntersecting } of entries) {
        target.toggleAttribute("data-motion-offscreen", !isIntersecting);
        if (isIntersecting) target.setAttribute("data-motion-seen", "");
      }
    });
    const watcher = new MutationObserver((records) => {
      for (const { addedNodes } of records) {
        for (const node of addedNodes) {
          if (!(node instanceof Element)) continue;
          if (node.matches("[data-motion-scope]")) register(node);
          node.querySelectorAll("[data-motion-scope]").forEach(register);
        }
      }
      for (const node of observed) {
        if (node.isConnected) continue;
        observed.delete(node);
        view.unobserve(node);
      }
    });
    function register(node: Element) {
      if (observed.has(node)) return;
      observed.add(node);
      node.setAttribute("data-motion-offscreen", "");
      view.observe(node);
    }
    document.querySelectorAll("[data-motion-scope]").forEach(register);
    watcher.observe(document.body, { childList: true, subtree: true });
    return () => {
      watcher.disconnect();
      view.disconnect();
      document.removeEventListener("visibilitychange", syncVisibility);
    };
  }, []);
  return null;
}
