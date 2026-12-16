import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  apiRequestWithMeta,
  RepositoryLookupError,
  resolveRepositoryUrl,
  setOperatorToken,
} from "../api";

let sessionValues: Map<string, string>;

describe("G2 resolveRepositoryUrl proxy flag behavior", () => {
  beforeEach(() => {
    sessionValues = new Map();
    vi.stubGlobal("sessionStorage", {
      getItem: (key: string) => sessionValues.get(key) ?? null,
      setItem: (key: string, value: string) => sessionValues.set(key, value),
      removeItem: (key: string) => sessionValues.delete(key),
    });
  });

  afterEach(() => {
    setOperatorToken("");
    vi.unstubAllGlobals();
  });

  it("adds the operator bearer token and CSRF marker to mutations without a cookie session", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) =>
      new Response(JSON.stringify({ ok: true }), { status: 200 })
    );
    vi.stubGlobal("fetch", fetchMock);
    setOperatorToken("test-operator-token-that-is-not-a-production-secret");

    await apiRequestWithMeta("/api/pipelines", { method: "POST", body: "{}" });

    const requestInit = fetchMock.mock.calls[0]?.[1] as RequestInit;
    const headers = new Headers(requestInit.headers);
    expect(headers.get("Authorization")).toBe("Bearer test-operator-token-that-is-not-a-production-secret");
    expect(headers.get("X-PipelineGuard-CSRF")).toBe("1");
    expect(requestInit.credentials).toBe("same-origin");
  });

  it("calls direct https://api.github.com by default when proxy flag is off", async () => {
    const calledUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.includes("/contents/")) {
        return new Response(JSON.stringify([{ type: "file", name: "ci.yml" }]), { status: 200 });
      }
      if (url.includes("/branches")) {
        return new Response(JSON.stringify([{ name: "main" }]), { status: 200 });
      }
      return new Response(JSON.stringify({ default_branch: "main" }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await resolveRepositoryUrl("https://github.com/acme/pipelineguard");
    expect(res.source).toBe("github-public");
    expect(calledUrls.every((u) => u.startsWith("https://api.github.com/"))).toBe(true);
  });

  it("uses backend proxy endpoint when useBackendProxy option is enabled", async () => {
    const calledUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calledUrls.push(url);
      return new Response(
        JSON.stringify({
          owner: "acme",
          repo: "pipelineguard",
          suggestedId: "pipe-pipelineguard",
          defaultBranch: "main",
          branches: ["main"],
          workflows: ["ci.yml"],
          source: "github-proxy",
          notFoundOrEmpty: false,
        }),
        { status: 200 }
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await resolveRepositoryUrl("https://github.com/acme/pipelineguard", {
      useBackendProxy: true,
    });
    expect(res.source).toBe("github-proxy");
    expect(calledUrls).toEqual([
      "/api/integrations/github/repository?owner=acme&repo=pipelineguard",
    ]);
  });

  it("R7: surfaces GitHub 403, 404, 429, and timeout errors instead of silent synthetic fallback", async () => {
    for (const [status, regex] of [
      [403, /403|denied/i],
      [404, /404|not found/i],
      [429, /429|rate limit/i],
    ] as const) {
      vi.stubGlobal(
        "fetch",
        vi.fn(async () => new Response(JSON.stringify({ message: "fail" }), { status }))
      );
      await expect(
        resolveRepositoryUrl("https://github.com/acme/private-repo")
      ).rejects.toThrowError(RepositoryLookupError);
      await expect(
        resolveRepositoryUrl("https://github.com/acme/private-repo")
      ).rejects.toThrow(regex);
    }

    const timeoutErr = new DOMException("Timed out", "TimeoutError");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw timeoutErr;
      })
    );
    await expect(
      resolveRepositoryUrl("https://github.com/acme/timeout-repo")
    ).rejects.toThrow(/timed out/i);

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Upstream rate limited" }), { status: 429 }))
    );
    await expect(
      resolveRepositoryUrl("https://github.com/acme/rate-limited", { useBackendProxy: true })
    ).rejects.toThrow(/rate limited/i);
  });
});
