import React, { useEffect, useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { Menu, X } from "lucide-react";
import { MotionControl } from "../../../motion/MotionControls";
import { BrandWordmark } from "../../../ui/BrandMark";
import { Button, buttonClasses } from "../../../ui/Button";
import { ThemeSwitch } from "../../shell/ThemeSwitch";

const sections = [
  ["playground", "Playground"],
  ["incidents", "Incidents"],
  ["how-it-works", "How it works"],
  ["rules", "Rules"],
] as const;

export function LandingNav({
  onOpenConnect,
}: {
  onOpenConnect: (opener?: HTMLElement | null) => void;
}) {
  const [activeSection, setActiveSection] = useState(() => window.location.hash.slice(1));
  const mobileMenu = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const syncHash = () => setActiveSection(window.location.hash.slice(1));
    window.addEventListener("hashchange", syncHash);
    return () => window.removeEventListener("hashchange", syncHash);
  }, []);

  const links = (onClick?: () => void) => sections.map(([id, label]) => (
    <a key={id} href={`#${id}`} aria-current={activeSection === id ? "location" : undefined}
      onClick={onClick} className="pg-label-md pg-section-link">
      {label}
    </a>
  ));

  return (
    <header className="pg-sticky-bar pg-site-nav sticky top-0">
      <div className="pg-container flex items-center justify-between gap-2 sm:gap-4">
        <div className="flex items-center gap-6 sm:gap-8 min-w-0">
          <a href="#top" className="no-underline shrink-0" aria-label="PipelineGuard home">
            <BrandWordmark />
          </a>

          <nav aria-label="Landing sections" className="hidden lg:flex items-center gap-6">
            {links()}
          </nav>
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
          <div className="hidden lg:block">
            <ThemeSwitch compact />
          </div>
          <MotionControl compact />
          <NavLink to="/app" className={buttonClasses("secondary", "compact")}>
            Dashboard
          </NavLink>
          <Button className="lg:hidden pg-icon-button" variant="ghost" size="compact" aria-label="Open navigation"
            onClick={() => mobileMenu.current?.showModal()}>
            <Menu size={20} strokeWidth={1.5} aria-hidden="true" />
          </Button>
          <div className="hidden lg:inline-flex">
            <Button
              variant="primary"
              size="compact"
              onClick={(e: React.MouseEvent<HTMLButtonElement>) => onOpenConnect(e.currentTarget)}
            >
              Connect repository
            </Button>
          </div>
        </div>
      </div>
      <dialog ref={mobileMenu} className="pg-mobile-drawer" aria-labelledby="landing-navigation-title">
        <header>
          <h2 id="landing-navigation-title" className="pg-headline-sm">Navigation</h2>
          <Button className="pg-icon-button" variant="ghost" size="compact" aria-label="Close navigation"
            onClick={() => mobileMenu.current?.close()}><X size={20} strokeWidth={1.5} aria-hidden="true" /></Button>
        </header>
        <nav aria-label="Landing sections">{links(() => mobileMenu.current?.close())}</nav>
        <ThemeSwitch />
      </dialog>
    </header>
  );
}
