import React, { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ThemeProvider } from "./theme";
import { ToastProvider } from "../ui/Toast";
import { LandingPage } from "../features/landing/LandingPage";
import { RouteScroll } from "./RouteScroll";

const DashboardRoutes = lazy(() => import("./DashboardRoutes")
  .then((module) => ({ default: module.DashboardRoutes })));

function RouteMetadata() {
  const { pathname } = useLocation();
  useEffect(() => {
    const existing = document.head.querySelector('meta[name="robots"]');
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

export function AppRouter() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <BrowserRouter>
          <RouteMetadata />
          <RouteScroll />
          <Suspense fallback={<div className="pg-container py-6" role="status">Opening console?</div>}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/app/*" element={<DashboardRoutes />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </ToastProvider>
    </ThemeProvider>
  );
}
