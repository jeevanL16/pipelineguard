import React, { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { ThemeProvider } from "./theme";
import { ToastProvider } from "../ui/Toast";
import { LandingPage } from "../features/landing/LandingPage";
import { MotionRuntime } from "../motion/MotionControls";
import { ErrorBoundary } from "./ErrorBoundary";
import { RouteScroll } from "./RouteScroll";

const DashboardRoutes = lazy(() => import("./DashboardRoutes")
  .then((module) => ({ default: module.DashboardRoutes })));

function RouteMetadata() {
  const { pathname } = useLocation();
  useEffect(() => {
    const existing = document.head.querySelector('meta[name="robots"]');
    document.title = pathname.startsWith("/app") ? "Console | PipelineGuard" : "PipelineGuard — Workflow, Secret & Artifact Inspection";
    if (pathname === "/app" || pathname.startsWith("/app/")) {
      const robots = existing ?? document.createElement("meta");
      robots.setAttribute("name", "robots");
      robots.setAttribute("content", "noindex, nofollow");
      if (!existing) document.head.append(robots);
    } else {
      existing?.remove();
    }
  }, [pathname]);
  return null;
}

export function NotFound() {
  return <main className="pg-container py-8"><h1 className="pg-headline-lg">Page not found</h1>
    <p className="pg-body-md pg-muted">Check the address or return to PipelineGuard.</p>
    <Link className="text-[var(--pg-primary)] underline" to="/">Return home</Link></main>;
}

export function AppRouter() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <BrowserRouter>
          <RouteMetadata />
          <MotionRuntime />
          <RouteScroll />
          <ErrorBoundary><Suspense fallback={<div className="pg-container py-6" role="status">Opening console…</div>}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/app/*" element={<DashboardRoutes />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense></ErrorBoundary>
        </BrowserRouter>
      </ToastProvider>
    </ThemeProvider>
  );
}
