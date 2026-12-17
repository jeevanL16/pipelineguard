import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "../../../app/theme";
import { resolveRepositoryUrl, setOperatorToken } from "../../../services/api";
import { ToastProvider } from "../../../ui";
import { SettingsPage } from "../../settings/SettingsPage";
import { ConnectRepositoryForm } from "../components/ConnectRepositoryForm";

describe("Public access frontend flows", () => {
  beforeEach(() => {
    const store = new Map<string, string>();
    vi.stubGlobal("sessionStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
      removeItem: (key: string) => store.delete(key),
    });
    setOperatorToken("");
    vi.restoreAllMocks();
  });

  it("renders ConnectRepositoryForm without requiring an operator token prompt", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <ConnectRepositoryForm />
      </MemoryRouter>
    );

    expect(html).toContain("Repository URL");
    expect(html).not.toContain("Set operator token");
  });

  it("describes operator token as optional administrator access in SettingsPage", () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(["settings-about"], {
      version: "1.1.0",
      commit_sha: "abc1234",
      environment: "production",
      database_backend: "postgresql",
      active_capabilities: [],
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

    expect(html).toContain("Administrator API access (Optional)");
    expect(html).toContain(
      "Public repository connection, workflow inspection, and security scans work without a token."
    );
  });

  it("resolves repository metadata via backend proxy without an operator token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          owner: "octocat",
          repo: "hello-world",
          suggestedId: "pipe-hello-world",
          defaultBranch: "main",
          branches: ["main"],
          workflows: ["ci.yml"],
          source: "github-proxy",
          notFoundOrEmpty: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await resolveRepositoryUrl("https://github.com/octocat/hello-world", {
      useBackendProxy: true,
    });

    expect(result.workflows).toEqual(["ci.yml"]);
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Headers;
    expect(headers.get("Authorization")).toBeNull();
  });
});
