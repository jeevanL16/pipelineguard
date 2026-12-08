import React, { useEffect, useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { Menu } from "lucide-react";
import { BrandWordmark, Button } from "../../../ui";
import { buttonClasses } from "../../../ui/Button";
import { ThemeSwitch } from "../../shell/ThemeSwitch";

const sections = [
  ["rules", "Rules"],
  ["architecture", "Architecture"],
  ["playground", "Playground"],
  ["how-it-works", "How it works"],
] as const;

export function LandingNav({
  onOpenConnect,
}: {
  onOpenConnect: (opener?: HTMLElement | null) => void;
}) {
  const [activeSection, setActiveSection] = useState(() => window.location.hash.slice(1));
  const mobileMenu = useRef<HTMLDetailsElement>(null);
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
    <header className="pg-sticky-bar sticky top-0 h-16">
      <div className="max-w-[1200px] mx-auto px-3 sm:px-6 h-full flex items-center justify-between gap-2 sm:gap-4">
        <div className="flex items-center gap-6 sm:gap-8 min-w-0">
          <a href="#top" className="no-underline shrink-0" aria-label="PipelineGuard home">
            <BrandWordmark className="pg-landing-wordmark" />
          </a>

          <nav aria-label="Landing sections" className="hidden lg:flex items-center gap-6">
            {links()}
            <a
              href="https://github.com/jeevanL16/pipelineguard"
              target="_blank"
              rel="noreferrer"
              className="pg-label-md text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] no-underline transition-colors"
            >
              GitHub
            </a>
          </nav>
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
          <div>
            <ThemeSwitch compact />
          </div>
          <NavLink to="/app" className={buttonClasses("secondary", "compact")}>
            Dashboard
          </NavLink>
          <details ref={mobileMenu} className="relative lg:hidden">
            <summary aria-label="Landing sections" className={buttonClasses("ghost", "compact")}>
              <Menu size={16} aria-hidden="true" />
            </summary>
            <nav aria-label="Landing sections" className="pg-panel absolute right-0 top-full grid px-4 py-2 min-w-max">
              {links(() => {
                if (mobileMenu.current) mobileMenu.current.open = false;
              })}
            </nav>
          </details>
          <div className="hidden sm:inline-flex">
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
    </header>
  );
}
