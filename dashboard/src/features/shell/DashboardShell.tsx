import React, { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import { PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { BrandWordmark, Button, Dialog, Panel, Skeleton, Tooltip } from "../../ui";
import { buttonClasses } from "../../ui/Button";
import {
  ALL_DASHBOARD_PAGES,
  DASHBOARD_NAV_GROUPS,
  SETTINGS_NAV_ITEM,
} from "./navConfig";
import { TopBar } from "./TopBar";
import { ThemeSwitch } from "./ThemeSwitch";
import { CommandPalette } from "./CommandPalette";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getBackendHealth,
  getOperatorSession,
  getPipelines,
  getSecurityEvents,
  SESSION_QUERY_KEY,
} from "../../services/api";
import { syncCriticalFavicon } from "../../app/theme";
import { runViewTransition } from "../../motion/motion";

const COLLAPSED_KEY = "pg-sidebar-collapsed";
const SCOPED_NAV_IDS = new Set([
  "overview",
  "findings",
  "incidents",
  "secrets",
  "artifacts",
  "runs",
  "audit",
]);
const PAGE_DESCRIPTIONS: Record<string, string> = {
  overview: "Pipeline activity, open risk, and recent decisions.",
  findings: "Investigate workflow, secret, and artifact findings.",
  incidents: "Prioritize and resolve active high-severity findings.",
  workflows: "Browse rules that check permissions, triggers, and third-party actions.",
  secrets: "Review masked findings and the rules used to scan credentials.",
  artifacts: "Compare a local artifact against a trusted SHA-256 digest.",
  pipelines: "Review monitored repositories and their highest open finding.",
  runs: "Track the status and duration of pipeline runs.",
  audit: "Review recorded changes to finding status.",
  settings: "Manage your session, appearance, and API connection.",
};

export interface DashboardOutletContext {
  openConnectDialog: (openerEl?: HTMLElement | null) => void;
  selectedPipelineId: string | null;
  setSelectedPipelineId: (pipelineId: string | null) => void;
}

export function DashboardShell({
  onOpenConnect,
}: {
  onOpenConnect: (openerEl?: HTMLElement | null) => void;
}) {
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const selectedPipelineId = searchParams.get("pipeline")?.trim() || null;

  const setSelectedPipelineId = (nextId: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (nextId) {
      next.set("pipeline", nextId);
    } else {
      next.delete("pipeline");
    }
    setSearchParams(next, { replace: true });
  };
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [consecutiveFailures, setConsecutiveFailures] = useState(0);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<number | null>(null);
  const cmdTriggerRef = useRef<HTMLButtonElement | null>(null);
  const session = useQuery({ queryKey: SESSION_QUERY_KEY, queryFn: getOperatorSession, retry: false });
  const hasAccess = Boolean(session.data?.authenticated || session.data?.development_access);
  const isSettings = /^\/app\/settings\/?$/.test(location.pathname);
  const needsSignIn = session.isSuccess && !hasAccess && !isSettings;

  useEffect(() => {
    const refresh = () => void queryClient.invalidateQueries({ queryKey: SESSION_QUERY_KEY });
    window.addEventListener("pipelineguard:unauthorized", refresh);
    return () => window.removeEventListener("pipelineguard:unauthorized", refresh);
  }, [queryClient]);

  // Health polling every 15s, paused when tab hidden, 2 failures -> Degraded
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      try {
        const res = await getBackendHealth();
        setConsecutiveFailures(0);
        setLastUpdatedAt(Date.now());
        return res;
      } catch (err) {
        setConsecutiveFailures((n) => n + 1);
        throw err;
      }
    },
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    retry: 0,
  });

  const eventsQuery = useQuery({
    queryKey: ["events", selectedPipelineId || "all"],
    queryFn: async () => {
      const data = await getSecurityEvents(selectedPipelineId);
      setLastUpdatedAt(Date.now());
      return data;
    },
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    enabled: hasAccess,
  });

  const pipelinesQuery = useQuery({
    queryKey: ["pipelines"],
    queryFn: getPipelines,
    refetchInterval: (q) => {
      const data = q.state.data;
      if (data?.some((p) => p.last_scan_status === "queued" || p.last_scan_status === "running")) {
        return 2_000;
      }
      return 15_000;
    },
    refetchIntervalInBackground: false,
    enabled: hasAccess,
  });

  const events = eventsQuery.data ?? [];
  const pipelines = pipelinesQuery.data ?? [];
  const hasDemoRows = pipelines.some((p) => Boolean(p.is_demo)) || events.some((e) => Boolean(e.is_demo));

  const lastScans = useRef(new Map<string, string | null | undefined>());
  useEffect(() => {
    if (!pipelinesQuery.data) return;
    const finishedScan = pipelinesQuery.data.some((pipeline) => {
      const previous = lastScans.current.get(pipeline.pipeline_id);
      return (previous === "queued" || previous === "running") &&
        (pipeline.last_scan_status === "done" || pipeline.last_scan_status === "failed");
    });
    lastScans.current = new Map(pipelinesQuery.data.map((pipeline) => [pipeline.pipeline_id, pipeline.last_scan_status]));
    if (finishedScan) {
      queryClient.invalidateQueries({ queryKey: ["events"] });
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["auditLogs"] });
    }
  }, [pipelinesQuery.data, queryClient]);

  const openEventsCount = events.filter(
    (e) => e.status === "OPEN" || e.status === "INVESTIGATING"
  ).length;

  const hasOpenCritical = events.some(
    (e) =>
      (e.status === "OPEN" || e.status === "INVESTIGATING") &&
      e.severity?.toUpperCase() === "CRITICAL"
  );

  useEffect(() => {
    syncCriticalFavicon(hasOpenCritical);
    return () => syncCriticalFavicon(false);
  }, [hasOpenCritical]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const el = e.target instanceof HTMLElement ? e.target : null;
      if (e.key === "?" && !e.ctrlKey && !e.metaKey && !e.altKey &&
        !el?.closest("input, textarea, select, [contenteditable]") && !document.querySelector('[role="dialog"]')) {
        e.preventDefault();
        setShortcutsOpen(true);
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const toggleCollapse = () => {
    const next = !collapsed;
    setCollapsed(next);
    try {
      localStorage.setItem(COLLAPSED_KEY, next ? "1" : "0");
    } catch {
      // ignore
    }
  };

  const activeConfig =
    ALL_DASHBOARD_PAGES.find((item) =>
      item.to === "/app"
        ? location.pathname === "/app" || location.pathname === "/app/"
        : location.pathname.startsWith(item.to)
    ) ?? ALL_DASHBOARD_PAGES[0];

  const handleManualRefresh = () => {
    queryClient.invalidateQueries();
  };

  const isFetching =
    healthQuery.isFetching || eventsQuery.isFetching || pipelinesQuery.isFetching;
  const isDegraded = consecutiveFailures >= 2;

  const renderNavContent = (isCompactRail: boolean, onItemClick?: () => void) => (
    <div className="flex flex-col h-full justify-between">
      <div>
        <div
          className={`h-14 flex items-center border-b border-[var(--pg-line)] ${
            isCompactRail ? "justify-center px-2" : "justify-between px-4"
          }`}
        >
          <NavLink
            to="/"
            onClick={() => onItemClick?.()}
            aria-label="PipelineGuard landing page"
            className="no-underline rounded-[8px] p-1"
          >
            <BrandWordmark compact={isCompactRail} />
          </NavLink>

          {!isCompactRail && (
            <button
              type="button"
              onClick={toggleCollapse}
              aria-label="Collapse sidebar"
              className="hidden sm:inline-flex p-1.5 rounded-[8px] text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] hover:bg-[var(--pg-raised)] cursor-pointer"
            >
              <PanelLeftClose size={16} strokeWidth={1.5} />
            </button>
          )}
        </div>

        <nav aria-label="Dashboard sections" className="p-2 space-y-4">
          {DASHBOARD_NAV_GROUPS.map((group) => (
            <div key={group.group} className="space-y-1">
              {!isCompactRail && (
                <div className="px-2.5 pt-1 pb-0.5 pg-label-sm text-[var(--pg-text-muted)]">
                  {group.group}
                </div>
              )}
              {group.items.map((item) => {
                const Icon = item.icon;
                const badgeCount =
                  item.badgeKey === "openFindings" ? openEventsCount : 0;

                const targetTo =
                  selectedPipelineId && SCOPED_NAV_IDS.has(item.id)
                    ? `${item.to}?pipeline=${encodeURIComponent(selectedPipelineId)}`
                    : item.to;

                const linkEl = (
                  <NavLink
                    key={item.id}
                    to={targetTo}
                    end={item.to === "/app"}
                    aria-label={isCompactRail ? item.label : undefined}
                    onClick={() => onItemClick?.()}
                    className={({ isActive }) =>
                      `flex items-center ${
                        isCompactRail ? "justify-center px-0" : "justify-between px-2.5"
                      } h-9 rounded-[8px] pg-label-md no-underline transition-colors duration-120 ${
                        isActive
                          ? "bg-[var(--pg-raised)] text-[var(--pg-text)]"
                          : "text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] hover:bg-[var(--pg-raised)]/50"
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <span className="flex items-center gap-2.5 min-w-0">
                          <Icon
                            size={16}
                            strokeWidth={1.5}
                            className={
                              isActive
                                ? "text-[var(--pg-primary)] shrink-0"
                                : "text-current shrink-0"
                            }
                          />
                          {!isCompactRail && <span className="truncate">{item.label}</span>}
                        </span>

                        {!isCompactRail && badgeCount > 0 && (
                          <span className="px-1.5 py-0.5 rounded-[4px] bg-[var(--pg-panel)] border border-[var(--pg-line)] text-[var(--pg-text)] pg-label-sm pg-tnum">
                            {badgeCount}
                          </span>
                        )}
                      </>
                    )}
                  </NavLink>
                );

                return isCompactRail ? (
                  <Tooltip key={item.id} content={item.label}>
                    {linkEl}
                  </Tooltip>
                ) : (
                  linkEl
                );
              })}
            </div>
          ))}
        </nav>
      </div>

      <div className="p-2 border-t border-[var(--pg-line)] space-y-1">
        {isCompactRail && (
          <Tooltip content="Expand sidebar">
            <button
              type="button"
              onClick={toggleCollapse}
              aria-label="Expand sidebar"
              className="hidden sm:flex w-full h-9 items-center justify-center rounded-[8px] text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] hover:bg-[var(--pg-raised)] cursor-pointer"
            >
              <PanelLeftOpen size={16} strokeWidth={1.5} />
            </button>
          </Tooltip>
        )}

        <NavLink
          to={SETTINGS_NAV_ITEM.to}
          aria-label={isCompactRail ? SETTINGS_NAV_ITEM.label : undefined}
          onClick={() => onItemClick?.()}
          className={({ isActive }) =>
            `flex items-center ${
              isCompactRail ? "justify-center px-0" : "gap-2.5 px-2.5"
            } h-9 rounded-[8px] pg-label-md no-underline transition-colors duration-120 ${
              isActive
                ? "bg-[var(--pg-raised)] text-[var(--pg-text)]"
                : "text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] hover:bg-[var(--pg-raised)]/50"
            }`
          }
        >
          <SETTINGS_NAV_ITEM.icon size={16} strokeWidth={1.5} />
          {!isCompactRail && <span>{SETTINGS_NAV_ITEM.label}</span>}
        </NavLink>

        {!isCompactRail && (
          <div className="lg:hidden px-2 pt-1 flex items-center justify-between gap-2">
            <span className="pg-label-sm text-[var(--pg-text-muted)]">Theme</span>
            <ThemeSwitch compact />
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[var(--pg-canvas)] text-[var(--pg-text)]">
      <a className="pg-skip-link" href="#dashboard-content">Skip to content</a>
      {/* Tablet compact 56px icon rail (640px–1023px) & desktop collapsible sidebar (>= 1024px) */}
      <aside
        className="hidden sm:block lg:hidden shrink-0 sticky top-0 h-screen border-r border-[var(--pg-line)] bg-[var(--pg-panel)]"
        style={{ width: "var(--pg-sidebar-collapsed-w)" }}
      >
        {renderNavContent(true)}
      </aside>
      <aside
        className="hidden lg:block shrink-0 sticky top-0 h-screen border-r border-[var(--pg-line)] bg-[var(--pg-panel)]"
        style={{
          width: collapsed ? "var(--pg-sidebar-collapsed-w)" : "var(--pg-sidebar-w)",
        }}
      >
        {renderNavContent(collapsed)}
      </aside>

      {/* Mobile drawer navigation (< 640px) via accessible Radix Dialog */}
      <DialogPrimitive.Root open={mobileOpen} onOpenChange={setMobileOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay
            className="fixed inset-0 z-50 sm:hidden"
            style={{ backgroundColor: "var(--pg-scrim)" }}
          />
          <DialogPrimitive.Content
            className="pg-console-drawer fixed top-0 left-0 bottom-0 z-50 w-[232px] bg-[var(--pg-panel)] border-r border-[var(--pg-line)] sm:hidden outline-none"
            style={{ boxShadow: "var(--pg-overlay-shadow)" }}
          >
            <DialogPrimitive.Title className="sr-only">Navigation menu</DialogPrimitive.Title>
            <DialogPrimitive.Description className="sr-only">
              Dashboard sections
            </DialogPrimitive.Description>
            <div className="relative h-full">
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="absolute top-3 right-3 p-1.5 rounded-[8px] text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] z-10 cursor-pointer"
              >
                <X size={16} strokeWidth={1.5} />
              </button>
              {renderNavContent(false, () => setMobileOpen(false))}
            </div>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      {/* Main Content */}
      <div className="pg-console flex-1 flex flex-col min-w-0">
        <TopBar
          pageTitle={activeConfig.label}
          onOpenShortcuts={() => setShortcutsOpen(true)}
          onOpenMobileNav={() => setMobileOpen(true)}
          onOpenCommandPalette={() => setPaletteOpen(true)}
          signedIn={Boolean(session.data?.authenticated)}
          commandButtonRef={cmdTriggerRef}
          onRefresh={handleManualRefresh}
          isFetching={isFetching}
          isDegraded={isDegraded}
          lastUpdatedAt={lastUpdatedAt}
        />

        <main id="dashboard-content" tabIndex={-1} className="pg-console-content">
          <header className="pg-page-header">
            <div>
              <h1 className="pg-headline-lg">{activeConfig.label}</h1>
              <p className="pg-body-md pg-muted">{PAGE_DESCRIPTIONS[activeConfig.id]}</p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              {hasAccess && pipelines.length > 0 && SCOPED_NAV_IDS.has(activeConfig.id) && (
                <div className="flex items-center gap-2">
                  <label htmlFor="pipeline-scope-select" className="pg-label-sm text-[var(--pg-text-muted)]">
                    Pipeline
                  </label>
                  <select
                    id="pipeline-scope-select"
                    aria-label="Filter by pipeline"
                    value={selectedPipelineId || ""}
                    onChange={(e) => setSelectedPipelineId(e.target.value || null)}
                    className="h-9 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-panel)] px-2.5 text-[13px] text-[var(--pg-text)] max-w-[240px]"
                  >
                    <option value="">All pipelines ({pipelines.length})</option>
                    {pipelines.map((pipe) => (
                      <option key={pipe.pipeline_id} value={pipe.pipeline_id}>
                        {pipe.pipeline_id}
                        {pipe.is_demo ? " (Demo)" : ""}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {hasAccess && ["overview", "pipelines"].includes(activeConfig.id) && (
                <Button onClick={(event) => onOpenConnect(event.currentTarget)}>Connect repository</Button>
              )}
            </div>
          </header>
          {hasAccess && hasDemoRows && (
            <div
              role="status"
              className="mb-4 rounded-[8px] border border-[var(--pg-line-strong)] bg-[var(--pg-raised)] px-3.5 py-2 text-[13px] text-[var(--pg-text-muted)]"
            >
              Demo mode enabled (PIPELINEGUARD_DEMO_MODE=true): sample records are labeled <strong>Demo</strong>.
            </div>
          )}
          <div key={location.pathname} className="pg-route-enter">
            {session.isPending && !isSettings ? (
              <Panel><Skeleton width="65%" /></Panel>
            ) : needsSignIn ? (
              <Panel className="space-y-3">
                <h2 className="pg-headline-md m-0">Sign in to the console</h2>
                <p className="pg-body-md text-[var(--pg-text-muted)] m-0">
                  Use the operator account to view pipeline telemetry and findings.
                </p>
                <NavLink className={buttonClasses("primary")} to="/app/settings">Go to sign in</NavLink>
              </Panel>
            ) : (
              <Outlet
                context={
                  {
                    openConnectDialog: onOpenConnect,
                    selectedPipelineId,
                    setSelectedPipelineId,
                  } satisfies DashboardOutletContext
                }
              />
            )}
          </div>
        </main>
      </div>

      <Dialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} title="Keyboard shortcuts">
        <dl className="grid grid-cols-[auto_1fr] gap-3 pg-body-sm">
          <dt><kbd>Ctrl / ⌘ K</kbd></dt><dd>Search the console</dd>
          <dt><kbd>J / K</kbd></dt><dd>Move through findings</dd>
          <dt><kbd>Enter</kbd></dt><dd>Inspect the focused finding</dd>
          <dt><kbd>Esc</kbd></dt><dd>Close the current dialog or drawer</dd>
        </dl>
      </Dialog>
      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        events={events}
        pipelines={pipelines}
        onOpenConnect={() => onOpenConnect(cmdTriggerRef.current)}
        onRefreshAll={handleManualRefresh}
      />
    </div>
  );
}
