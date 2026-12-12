import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ThemeProvider } from "../../../app/theme";
import { ToastProvider } from "../../../ui";
import { SettingsPage } from "../SettingsPage";

describe("SettingsPage About panel", () => {
  it("renders the About panel structure with runtime capabilities data pre-seeded", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["settings-about"], {
      version: "1.0.0",
      commit_sha: "abc123def456",
      environment: "development",
      database_backend: "sqlite",
      active_capabilities: [
        {
          key: "workflow_scanning",
          label: "GitHub Actions workflow static scanning (PG-WF-001..023)",
          category: "Core",
          active: true,
        },
        {
          key: "inactive_hidden",
          label: "Should Never Display Because Active False",
          category: "Optional",
          active: false,
        },
      ],
    });
    queryClient.setQueryData(["operator-session"], {
      authenticated: true,
      development_access: false,
    });

    const html = renderToStaticMarkup(
      <MemoryRouter>
        <ThemeProvider>
          <QueryClientProvider client={queryClient}>
            <ToastProvider>
              <SettingsPage />
            </ToastProvider>
          </QueryClientProvider>
        </ThemeProvider>
      </MemoryRouter>
    );

    expect(html).toContain("About");
    expect(html).toContain("v1.0.0");
    expect(html).toContain("abc123def456");
    expect(html).toContain("GitHub Actions workflow static scanning (PG-WF-001..023)");
    expect(html).not.toContain("Should Never Display Because Active False");
  });
});
