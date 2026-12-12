import React, { useEffect, useRef, useState } from "react";
import { ChevronRight, CircleUserRound, Menu, RefreshCw, Search } from "lucide-react";
import { NavLink } from "react-router-dom";
import { MotionControl } from "../../motion/MotionControls";
import { Kbd } from "../../ui/Button";
import { ThemeSwitch } from "./ThemeSwitch";

function formatRelativeAge(updatedAtMs: number | null, nowMs: number): string {
  if (!updatedAtMs) return "Checking…";
  const diffSec = Math.max(0, Math.floor((nowMs - updatedAtMs) / 1000));
  if (diffSec < 3) return "Updated just now";
  if (diffSec < 60) return `Updated ${diffSec}s ago`;
  const mins = Math.floor(diffSec / 60);
  return `Updated ${mins}m ago`;
}

export interface TopBarProps {
  pageTitle: string;
  onOpenShortcuts: () => void;
  onOpenMobileNav: () => void;
  onOpenCommandPalette: () => void;
  signedIn: boolean;
  commandButtonRef?: React.RefObject<HTMLButtonElement | null>;
  onRefresh: () => void;
  isFetching: boolean;
  isDegraded: boolean;
  lastUpdatedAt: number | null;
}

export function TopBar({
  pageTitle,
  onOpenShortcuts,
  onOpenMobileNav,
  onOpenCommandPalette,
  signedIn,
  commandButtonRef,
  onRefresh,
  isFetching,
  isDegraded,
  lastUpdatedAt,
}: TopBarProps) {
  const [nowMs, setNowMs] = useState(() => Date.now());
  const refreshBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    let interval: number | undefined;
    const tick = () => setNowMs(Date.now());
    const sync = () => {
      window.clearInterval(interval);
      if (!document.hidden) {
        tick();
        interval = window.setInterval(tick, 5000);
      }
    };
    document.addEventListener("visibilitychange", sync);
    sync();
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", sync);
    };
  }, []);

  return (
    <header className="pg-sticky-bar pg-console-topbar flex items-center justify-between gap-2 sm:gap-3 sticky top-0">
      <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileNav}
          aria-label="Open navigation menu"
          className="pg-console-menu pg-toolbar-icon"
        >
          <Menu size={18} strokeWidth={1.5} />
        </button>
        <nav aria-label="Breadcrumbs" className="flex items-center gap-2 min-w-0 pg-body-sm">
          <NavLink to="/app" end className="pg-muted hidden sm:inline">Console</NavLink>
          <ChevronRight size={14} strokeWidth={1.5} className="hidden sm:block pg-muted" aria-hidden="true" />
          <span aria-current="page" className="truncate block">{pageTitle}</span>
        </nav>
      </div>

      <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
        <div className="relative inline-flex">
          <button
            ref={commandButtonRef}
            type="button"
            onClick={onOpenCommandPalette}
            aria-label="Search"
            aria-keyshortcuts="Control+K Meta+K"
            className="pg-toolbar-icon gap-2 px-2.5 sm:pr-16 pg-body-sm"
          >
            <Search size={14} strokeWidth={1.5} />
            <span className="hidden md:inline">Search</span>
          </button>
          <span className="pointer-events-none absolute right-2.5 inset-y-0 hidden sm:inline-flex items-center" aria-hidden="true">
            <Kbd>Ctrl K</Kbd>
          </span>
        </div>

        <div className="hidden xl:block">
          <ThemeSwitch compact />
        </div>

        {/* Static status indicator + accessible text + relative time (no pulsing dot per DESIGN.md) */}
        <div
          className="hidden sm:inline-flex items-center gap-2 px-2.5 h-8 rounded-[var(--pg-radius-sm)] border border-[var(--pg-line)] bg-[var(--pg-panel)] pg-body-sm"
          title={
            isDegraded
              ? `Degraded — ${formatRelativeAge(lastUpdatedAt, nowMs)}`
              : `API status — ${formatRelativeAge(lastUpdatedAt, nowMs)}`
          }
        >
          <span
            aria-hidden="true"
            className="w-2 h-2 rounded-full shrink-0"
            style={{
              backgroundColor: isDegraded ? "var(--pg-high)" : lastUpdatedAt ? "var(--pg-pass)" : "var(--pg-info)",
            }}
          />
          <span className="text-[var(--pg-text)] pg-label-sm sr-only sm:not-sr-only">
            {isDegraded ? "Degraded" : lastUpdatedAt ? "Connected" : "Checking"}
          </span>
          <span className="text-[var(--pg-text-muted)] pg-label-sm pg-tnum hidden xl:inline">
            {formatRelativeAge(lastUpdatedAt, nowMs)}
          </span>
        </div>

        <button
          ref={refreshBtnRef}
          type="button"
          onClick={onRefresh}
          aria-label={isFetching ? "Refreshing telemetry" : "Refresh telemetry"}
          className="pg-toolbar-icon"
        >
          <RefreshCw
            size={15}
            strokeWidth={1.5}
            className={isFetching ? "motion-safe:animate-spin text-[var(--pg-primary)]" : ""}
          />
        </button>
        <MotionControl compact />
        <details className="pg-account-menu"
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
          }}
          onKeyDown={(event) => {
            if (event.key !== "Escape" || !event.currentTarget.open) return;
            event.currentTarget.open = false;
            event.currentTarget.querySelector("summary")?.focus();
          }}>
          <summary aria-label="Account menu" className="pg-toolbar-icon">
            <CircleUserRound size={20} strokeWidth={1.5} aria-hidden="true" />
          </summary>
          <div className="pg-panel" data-tone="raised">
            <button type="button" className="text-left pg-body-sm cursor-pointer" aria-keyshortcuts="?"
              onClick={onOpenShortcuts}>Keyboard shortcuts <Kbd>?</Kbd></button>
            <p className="pg-body-sm pg-muted">{signedIn ? "Operator signed in" : "Operator account"}</p>
            <NavLink to="/app/settings" onClick={(event) => event.currentTarget.closest("details")?.removeAttribute("open")}>
              Account settings
            </NavLink>
          </div>
        </details>
      </div>
    </header>
  );
}
