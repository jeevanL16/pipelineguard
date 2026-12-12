import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { chromium } from "playwright";

const require = createRequire(import.meta.url);
const axeSource = fs.readFileSync(require.resolve("axe-core"), "utf8");

const PORT = 4192;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const DASHBOARD_DIR = path.resolve(import.meta.dirname, "..");

function resolveChromiumExecutable() {
  const localAppData = process.env.LOCALAPPDATA || "";
  const candidates = [
    path.join(localAppData, "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe"),
    path.join(
      localAppData,
      "ms-playwright",
      "chromium_headless_shell-1243",
      "chrome-headless-shell-win64",
      "chrome-headless-shell.exe"
    ),
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  ];
  return candidates.find((p) => fs.existsSync(p));
}

function startPreviewServer() {
  const viteBin = path.join(DASHBOARD_DIR, "node_modules", "vite", "bin", "vite.js");
  const child = spawn(
    process.execPath,
    [viteBin, "preview", "--port", String(PORT), "--host", "127.0.0.1", "--strictPort"],
    { cwd: DASHBOARD_DIR, stdio: ["ignore", "pipe", "pipe"] }
  );
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Preview server timeout")), 15000);
    const onData = (chunk) => {
      const text = chunk.toString();
      if (text.includes(String(PORT)) || text.includes("Local:")) {
        clearTimeout(timer);
        resolve(child);
      }
    };
    child.stdout.on("data", onData);
    child.stderr.on("data", onData);
    child.on("exit", (code) => {
      clearTimeout(timer);
      if (code !== 0) reject(new Error(`Preview exited early: ${code}`));
    });
  });
}

async function runAxe(page, label) {
  await page.evaluate(axeSource);
  const res = await page.evaluate(async () => {
    return window.axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
    });
  });
  if (res.violations.length > 0) {
    const diag = await page.evaluate(() => ({
      url: location.href,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      theme: document.documentElement.dataset.theme || localStorage.getItem("pg-theme") || "unknown",
    }));
    throw new Error(
      `Axe violations on ${label} (${JSON.stringify(diag)}): ${JSON.stringify(
        res.violations.map((v) => ({
          id: v.id,
          impact: v.impact,
          nodes: v.nodes.map((n) => ({ target: n.target, html: n.html.slice(0, 180) })),
        })),
        null,
        2
      )}`
    );
  }
}

async function main() {
  const executablePath = resolveChromiumExecutable();
  if (!executablePath) {
    throw new Error("Chromium executable not found for Playwright verification");
  }
  const server = await startPreviewServer();
  const browser = await chromium.launch({ executablePath, headless: true });

  const evidenceDir = process.env.PG_RELEASE_EVIDENCE_DIR;
  const nowIso = new Date().toISOString();
  const state = {
    pipelines: [],
    events: [],
    runs: [],
    audits: [],
    seenEventQueries: [],
  };

  try {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 912 }, deviceScaleFactor: evidenceDir ? 2 : 1 });
    await ctx.addInitScript(() => {
      if (!localStorage.getItem("pg-theme")) localStorage.setItem("pg-theme", "dark");
    });
    const page = await ctx.newPage();

    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(String(e)));

    try {

    // Mock GitHub API responses cleanly
    await page.route("https://api.github.com/**", async (route) => {
      const url = route.request().url();
      if (url.includes("/repos/acme/clean-repo")) {
        if (url.includes("/contents/")) {
          return route.fulfill({ json: [{ type: "file", name: "ci.yml" }] });
        }
        if (url.includes("/branches")) {
          return route.fulfill({ json: [{ name: "main" }] });
        }
        return route.fulfill({ json: { default_branch: "main" } });
      }
      if (url.includes("/repos/acme/vuln-repo")) {
        if (url.includes("/contents/")) {
          return route.fulfill({ json: [{ type: "file", name: "pr.yml" }] });
        }
        if (url.includes("/branches")) {
          return route.fulfill({ json: [{ name: "main" }] });
        }
        return route.fulfill({ json: { default_branch: "main" } });
      }
      if (url.includes("/repos/acme/private-404")) {
        return route.fulfill({ status: 404, json: { message: "Not Found" } });
      }
      if (url.includes("/repos/acme/forbidden-403")) {
        return route.fulfill({ status: 403, json: { message: "Forbidden" } });
      }
      return route.fulfill({ status: 429, json: { message: "API rate limit exceeded" } });
    });

    // Stateful backend API mock reflecting server-side scoping & scan state
    await page.route(`${BASE_URL}/api/**`, async (route) => {
      const req = route.request();
      const parsed = new URL(req.url());
      const pathname = parsed.pathname;
      const method = req.method();

      if (pathname === "/api/auth/session") {
        return route.fulfill({ json: { authenticated: false, development_access: true } });
      }
      if (pathname === "/api/health") {
        return route.fulfill({ json: { status: "healthy", service: "pipelineguard" } });
      }

      if (pathname === "/api/pipelines" && method === "GET") {
        return route.fulfill({ json: state.pipelines });
      }

      if (pathname === "/api/pipelines" && method === "POST") {
        const body = req.postDataJSON();
        const pid = body.pipeline_id;
        const rowId = state.pipelines.length + 1;

        if (body.repository?.includes("vuln-repo")) {
          state.pipelines.unshift({
            id: rowId,
            pipeline_id: pid,
            name: pid,
            repository: body.repository,
            branch: body.branch || "main",
            status: "ACTIVE",
            is_demo: false,
            last_scan_status: "done",
            last_scan_files: 1,
            last_scan_ref: "deadbeef12345678",
            last_scan_at: nowIso,
            created_at: nowIso,
          });
          state.events.unshift({
            id: 101,
            event_id: "EVT-VULN-1",
            pipeline_id: pid,
            source: "workflow",
            event_type: "PG-WF-001",
            severity: "CRITICAL",
            risk_score: 95,
            status: "OPEN",
            description: "Untrusted issue body passed into shell run block.",
            file_path: ".github/workflows/pr.yml",
            line_number: 12,
            code_snippet: 'run: echo "${{ github.event.issue.body }}"',
            commit_sha: "deadbeef12345678",
            is_demo: false,
            timestamp: nowIso,
            created_at: nowIso,
          });
          state.runs.unshift({
            id: 201,
            run_id: "scan-deadbeef-1",
            pipeline_id: rowId,
            branch: "main",
            status: "FAILED",
            risk_score: 95,
            is_demo: false,
            started_at: nowIso,
            completed_at: nowIso,
            created_at: nowIso,
          });
        } else {
          state.pipelines.unshift({
            id: rowId,
            pipeline_id: pid,
            name: pid,
            repository: body.repository,
            branch: body.branch || "main",
            status: "ACTIVE",
            is_demo: false,
            last_scan_status: "done",
            last_scan_files: 1,
            last_scan_ref: "cafebabe87654321",
            last_scan_at: nowIso,
            created_at: nowIso,
          });
          state.runs.unshift({
            id: 202,
            run_id: "scan-cafebabe-1",
            pipeline_id: rowId,
            branch: "main",
            status: "SUCCESS",
            risk_score: 0,
            is_demo: false,
            started_at: nowIso,
            completed_at: nowIso,
            created_at: nowIso,
          });
        }
        return route.fulfill({ status: 201, json: state.pipelines[0] });
      }

      if (pathname.startsWith("/api/pipelines/") && method === "DELETE") {
        const pid = decodeURIComponent(pathname.split("/")[3]);
        state.pipelines = state.pipelines.filter((p) => p.pipeline_id !== pid);
        state.events = state.events.filter((e) => e.pipeline_id !== pid);
        return route.fulfill({ json: { deleted: pid } });
      }

      if (pathname === "/api/events" && method === "GET") {
        const scopedPid = parsed.searchParams.get("pipeline_id");
        state.seenEventQueries.push(scopedPid || "ALL");
        const out = scopedPid ? state.events.filter((e) => e.pipeline_id === scopedPid) : state.events;
        return route.fulfill({ json: out });
      }

      if (pathname === "/api/runs" && method === "GET") {
        const scopedPid = parsed.searchParams.get("pipeline_id");
        if (!scopedPid) return route.fulfill({ json: state.runs });
        const pipe = state.pipelines.find((p) => p.pipeline_id === scopedPid);
        return route.fulfill({
          json: pipe ? state.runs.filter((r) => r.pipeline_id === pipe.id) : [],
        });
      }

      if (pathname === "/api/audit-logs" && method === "GET") {
        return route.fulfill({ json: state.audits });
      }

      return route.fulfill({ json: [] });
    });

    // 1. Connect Clean Repo from onboarding /app
    await page.goto(`${BASE_URL}/app`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("#connect-repo-url", { timeout: 10000 });
    await page.fill("#connect-repo-url", "https://github.com/acme/clean-repo");
    await page.getByRole("button", { name: "Check repository" }).click();
    await page.waitForSelector("#connect-pipeline-id", { timeout: 5000 });
    await page.locator("form").getByRole("button", { name: "Connect repository" }).click();
    await page.waitForURL("**/app/pipelines", { timeout: 5000 });
    await page.waitForSelector("text=pipe-clean-repo", { timeout: 5000 });

    // 2. Test GitHub 404 & 403 surface clearly (R7 / R9(e))
    await page.getByRole("button", { name: "Connect repository" }).first().click();
    await page.waitForSelector("#connect-repo-url", { timeout: 5000 });
    await page.fill("#connect-repo-url", "https://github.com/acme/private-404");
    await page.getByRole("button", { name: "Check repository" }).click();
    await page.waitForSelector("[role='alert']:has-text('404')", { timeout: 5000 });

    await page.fill("#connect-repo-url", "https://github.com/acme/forbidden-403");
    await page.getByRole("button", { name: "Check repository" }).click();
    await page.waitForSelector("[role='alert']:has-text('403')", { timeout: 5000 });

    // 3. Connect Vulnerable Repo (R9(f))
    const dlg = page.locator('[role="dialog"]');
    await page.fill("#connect-repo-url", "https://github.com/acme/vuln-repo");
    await page.getByRole("button", { name: "Check repository" }).click();
    await page.waitForSelector("#connect-pipeline-id", { timeout: 5000 });
    await dlg.getByRole("button", { name: "Connect repository" }).click();
    await page.waitForSelector("text=pipe-vuln-repo", { timeout: 5000 });

    // Ensure Connect dialog closes completely before running axe audit
    await page.waitForSelector("[role='dialog']", { state: "detached", timeout: 5000 });
    await runAxe(page, "/app/pipelines (dark)");

    // 4. Add a failed-scan pipeline & zero-CI pipeline to verify failed/empty + duplicate delete UI
    state.pipelines.push(
      {
        id: 3,
        pipeline_id: "pipe-failed-repo",
        name: "pipe-failed-repo",
        repository: "https://github.com/acme/private-x",
        branch: "main",
        status: "ACTIVE",
        is_demo: false,
        last_scan_status: "failed",
        last_scan_error: "GitHub repository not found (HTTP 404). Configure GITHUB_TOKEN for private repos.",
        created_at: nowIso,
      },
      {
        id: 4,
        pipeline_id: "pipe-noci-repo",
        name: "pipe-noci-repo",
        repository: "https://github.com/acme/noci",
        branch: "main",
        status: "ACTIVE",
        is_demo: false,
        last_scan_status: "done",
        last_scan_files: 0,
        last_scan_error: "No CI files found",
        created_at: nowIso,
      }
    );
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector("text=No CI files found", { timeout: 5000 });
    await page.waitForSelector("text=Scan failed", { timeout: 5000 });

    // 5. Navigate to Findings via View findings link -> scoped ?pipeline=pipe-vuln-repo
    await page.locator('a[href="/app/findings?pipeline=pipe-vuln-repo"]').click();
    await page.waitForURL("**/app/findings?pipeline=pipe-vuln-repo", { timeout: 5000 });
    await page.getByRole("row").filter({ hasText: ".github/workflows/pr.yml:12" }).waitFor();

    // Open Evidence Drawer & verify R6 headings
    await page.getByRole("row").filter({ hasText: ".github/workflows/pr.yml:12" }).click();
    await page.waitForSelector("text=Rule guidance (not your code)", { timeout: 5000 });
    await page.getByRole("dialog").getByRole("definition").filter({ hasText: ".github/workflows/pr.yml:12" }).waitFor();
    await page.keyboard.press("Escape");
    await page.getByRole("dialog").waitFor({ state: "detached" });
    await page.waitForURL((url) => !url.searchParams.has("finding"));

    // 6. Switch selector to clean-repo -> empty findings; then back to vuln-repo
    await page.selectOption("#pipeline-scope-select", "pipe-clean-repo");
    await page.waitForSelector("text=No findings recorded", { timeout: 5000 });
    await page.selectOption("#pipeline-scope-select", "pipe-vuln-repo");
    await page.getByRole("row").filter({ hasText: ".github/workflows/pr.yml:12" }).waitFor();
    await runAxe(page, "/app/findings?pipeline=pipe-vuln-repo (dark)");

    // 7. Verify Overview failed state rendering when pipe-failed-repo selected & axe on light theme
    await page.goto(`${BASE_URL}/app?pipeline=pipe-failed-repo`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("[role='alert']:has-text('Latest scan failed for pipe-failed-repo')", { timeout: 5000 });
    await runAxe(page, "/app?pipeline=pipe-failed-repo (dark)");

    await page.evaluate(() => {
      localStorage.setItem("pg-theme", "light");
    });
    await page.goto(`${BASE_URL}/app?pipeline=pipe-vuln-repo`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("text=Untrusted issue body passed into shell run block", { timeout: 5000 });
    await page.locator("html[data-theme=light]").waitFor();
    await runAxe(page, "/app?pipeline=pipe-vuln-repo (light)");

    await page.goto(`${BASE_URL}/app`);
    const gates = page.getByRole("list", { name: "Gate status across pipelines" });
    await gates.getByRole("listitem").filter({ hasText: "pipe-vuln-repo" }).getByText("BLOCK", { exact: true }).waitFor();
    await gates.getByRole("listitem").filter({ hasText: "pipe-clean-repo" }).getByText("PASS", { exact: true }).waitFor();
    if (evidenceDir) {
      fs.mkdirSync(evidenceDir, { recursive: true });
      for (const theme of ["light", "dark"]) {
        await page.evaluate((value) => localStorage.setItem("pg-theme", value), theme);
        await page.reload();
        await page.locator(`html[data-theme=${theme}]`).waitFor();
        await gates.getByText("BLOCK", { exact: true }).waitFor();
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: path.join(evidenceDir, `preview-${theme}.png`), animations: "disabled" });
      }
      await page.screenshot({ path: path.join(evidenceDir, "overview-recorded-scan.png"), scale: "css",
        clip: { x: 0, y: 0, width: 1440, height: 900 } });
      await page.goto(`${BASE_URL}/app/findings?pipeline=pipe-vuln-repo`);
      await page.getByRole("row").filter({ hasText: ".github/workflows/pr.yml:12" }).waitFor();
      await page.screenshot({ path: path.join(evidenceDir, "findings-recorded-scan.png"), scale: "css", clip: { x: 0, y: 0, width: 1440, height: 900 } });
      await page.getByRole("row").filter({ hasText: ".github/workflows/pr.yml:12" }).click();
      await page.getByRole("dialog").waitFor();
      await page.screenshot({ path: path.join(evidenceDir, "findings-evidence.png"), scale: "css", clip: { x: 0, y: 0, width: 1440, height: 900 }, animations: "disabled" });
    }

    // 8. Delete pipe-failed-repo cleanly via dialog confirmation
    await page.goto(`${BASE_URL}/app/pipelines`, { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "Delete pipeline pipe-failed-repo" }).click();
    await page.getByRole("button", { name: "Delete pipeline" }).click();
    await page.waitForSelector("text=Removed pipeline pipe-failed-repo.", { timeout: 5000 });
    await page.getByRole("button", { name: "Delete pipeline pipe-failed-repo" }).waitFor({
      state: "detached",
      timeout: 5000,
    });

    if (pageErrors.length > 0) {
      throw new Error(`Console/page errors detected: ${pageErrors.join("; ")}`);
    }
    if (
      !state.seenEventQueries.includes("pipe-clean-repo") ||
      !state.seenEventQueries.includes("pipe-vuln-repo")
    ) {
      throw new Error(`Expected server-side pipeline_id queries, saw: ${JSON.stringify(state.seenEventQueries)}`);
    }

    console.log(
      JSON.stringify(
        {
          playwrightR9f: "PASSED",
          axeViolations: 0,
          scopedQueriesVerified: Array.from(new Set(state.seenEventQueries)),
        },
        null,
        2
      )
    );
    } catch (err) {
      const diagUrl = page.url();
      const diagText = await page.locator("body").innerText().catch(() => "");
      const outDir = path.join(os.tmpdir(), "pipelineguard-playwright-diag");
      fs.mkdirSync(outDir, { recursive: true });
      await page.screenshot({ path: path.join(outDir, "failure.png") }).catch(() => {});
      console.error(`FAILURE DIAGNOSTIC URL=${diagUrl}\nBODY=${diagText.slice(0, 1000)}`);
      throw err;
    }
  } finally {
    await browser.close();
    server.kill();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
