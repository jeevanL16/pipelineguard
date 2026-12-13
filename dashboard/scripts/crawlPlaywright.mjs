import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { chromium, firefox, webkit } from "playwright";

const PORT = 4196;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const DASHBOARD_DIR = path.resolve(import.meta.dirname, "..");
const REPO_ROOT = path.resolve(DASHBOARD_DIR, "..");
const VIDEO_DIR = path.join(REPO_ROOT, "release-artifacts", "demo");

function resolveChromiumExecutable() {
  const localAppData = process.env.LOCALAPPDATA || "";
  const candidates = [
    process.env.PG_CHROME_PATH,
    path.join(localAppData, "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe"),
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  ].filter(Boolean);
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

function attachApiMocks(context) {
  const now = new Date().toISOString();
  const pipelines = [
    {
      id: 1,
      pipeline_id: "pipe-release-demo",
      name: "demo/ci-hardened",
      repository: "https://github.com/org/ci-hardened",
      branch: "main",
      status: "ACTIVE",
      is_demo: false,
      last_scan_at: now,
      last_scan_status: "done",
      last_scan_ref: "0123456789abcdef0123456789abcdef01234567",
      last_scan_error: null,
      last_scan_files: 2,
      created_at: now,
    },
  ];
  const events = [
    {
      id: 1,
      event_id: "EVT-CRAWL-1",
      pipeline_id: "pipe-release-demo",
      source: "workflow",
      event_type: "PG-WF-001",
      severity: "CRITICAL",
      risk_score: 95,
      status: "OPEN",
      description: "Untrusted context github.event.issue.title interpolated in shell run step",
      file_path: ".github/workflows/ci.yml",
      line_number: 14,
      code_snippet: 'run: echo "${{ github.event.issue.title }}"',
      fingerprint: "a".repeat(64),
      commit_sha: "0123456789abcdef0123456789abcdef01234567",
      is_demo: false,
      timestamp: now,
      created_at: now,
    },
  ];
  const runs = [
    {
      id: 1,
      run_id: "scan-01234567-abc",
      pipeline_id: 1,
      branch: "main",
      status: "FAILED",
      risk_score: 95,
      is_demo: false,
      started_at: now,
      completed_at: now,
      created_at: now,
    },
  ];
  const audits = [
    {
      id: 1,
      event_id: "EVT-CRAWL-1",
      previous_status: null,
      new_status: "OPEN",
      actor: "scanner",
      reason: "detected in scan 0123456789ab",
      is_demo: false,
      changed_at: now,
    },
  ];

  return context.route("**/api/**", async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    const p = u.pathname;
    if (p === "/api/health") {
      return route.fulfill({ json: { status: "healthy", service: "pipelineguard-api", version: "1.0.0" } });
    }
    if (p === "/api/test") {
      return route.fulfill({ json: { message: "React and FastAPI connection successful", backend: "PipelineGuard API" } });
    }
    if (p === "/api/auth/session") {
      return route.fulfill({ json: { authenticated: true, development_access: false } });
    }
    if (p === "/api/settings/about") {
      return route.fulfill({
        json: {
          version: "1.0.0",
          commit_sha: "e32d62a",
          environment: "development",
          database_backend: "sqlite",
          active_capabilities: [
            { key: "workflow_scanning", label: "GitHub Actions workflow static scanning (PG-WF-001..023)", category: "Core", active: true },
            { key: "secrets_detection", label: "Secret pattern & credential detection with snippet redaction", category: "Core", active: true },
            { key: "artifact_hash_verification", label: "SHA-256 artifact integrity verification", category: "Core", active: true },
            { key: "audit_log", label: "Append-only security finding audit trail", category: "Core", active: true },
          ],
        },
      });
    }
    if (p === "/api/pipelines/scan-config") {
      return route.fulfill({
        json: { github_token_configured: true, token_env_var: "GITHUB_TOKEN", unscanned_count: 0 },
      });
    }
    if (p === "/api/pipelines") {
      return route.fulfill({
        json: pipelines,
        headers: { "X-Total-Count": String(pipelines.length) },
      });
    }
    if (p === "/api/events") {
      return route.fulfill({
        json: events,
        headers: { "X-Total-Count": String(events.length) },
      });
    }
    if (p === "/api/runs") {
      return route.fulfill({
        json: runs,
        headers: { "X-Total-Count": String(runs.length) },
      });
    }
    if (p === "/api/audit-logs") {
      return route.fulfill({
        json: audits,
        headers: { "X-Total-Count": String(audits.length) },
      });
    }
    if (p.endsWith("/status") && req.method() === "PATCH") {
      const payload = JSON.parse(req.postData() || "{}");
      events[0].status = payload.status || "RESOLVED";
      return route.fulfill({ json: events[0] });
    }
    return route.fulfill({ status: 404, json: { detail: "Not found in crawl mock" } });
  });
}

async function crawlRoutesAndInteractions(browser, label, { recordVideo = false } = {}) {
  fs.mkdirSync(VIDEO_DIR, { recursive: true });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    ...(recordVideo ? { recordVideo: { dir: VIDEO_DIR, size: { width: 1280, height: 800 } } } : {}),
  });
  await attachApiMocks(context);
  const page = await context.newPage();

  const consoleErrors = [];
  const consoleWarnings = [];
  const pageErrors = [];
  const unexpectedRequests = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
    else if (msg.type() === "warning") {
      consoleWarnings.push(`${page.url()}: ${msg.text()}`);
      console.log(`CONSOLE_WARNING [${label}] ${page.url()}: ${msg.text()}`);
    }
  });
  page.on("pageerror", (err) => pageErrors.push(err.message));
  page.on("requestfailed", (req) => {
    const errText = req.failure()?.errorText || "";
    if (errText === "net::ERR_ABORTED" && req.resourceType() === "other") return;
    unexpectedRequests.push(`${req.method()} ${req.url()} -> ${errText}`);
  });

  const routes = [
    "/",
    "/app",
    "/app/findings",
    "/app/incidents",
    "/app/workflows",
    "/app/secrets",
    "/app/artifacts",
    "/app/pipelines",
    "/app/runs",
    "/app/audit",
    "/app/settings",
  ];

  let landingCls = 0;
  try {
    for (const r of routes) {
      const resp = await page.goto(BASE_URL + r, { waitUntil: "networkidle" });
      assert.equal(resp?.status(), 200, `${label} ${r} HTTP status`);
      await page.getByRole("heading", { level: 1 }).first().waitFor();

      if (r === "/") {
        landingCls = await page.evaluate(() => {
          return new Promise((resolve) => {
            if (
              typeof PerformanceObserver === "undefined" ||
              !Array.isArray(PerformanceObserver.supportedEntryTypes) ||
              !PerformanceObserver.supportedEntryTypes.includes("layout-shift")
            ) {
              resolve(0);
              return;
            }
            let cls = 0;
            const obs = new PerformanceObserver((list) => {
              for (const entry of list.getEntries()) {
                if (!entry.hadRecentInput) cls += entry.value;
              }
            });
            try {
              obs.observe({ type: "layout-shift", buffered: true });
            } catch {
              resolve(0);
              return;
            }
            setTimeout(() => {
              obs.disconnect();
              resolve(cls);
            }, 300);
          });
        });

        // Click "View fixed scan" in HeroScanDemo and verify toggle back to original scan
        await page.getByRole("button", { name: "View fixed scan" }).click();
        await page.getByRole("button", { name: "View original scan" }).waitFor();
        await page.getByRole("button", { name: "View original scan" }).click();
        await page.getByRole("button", { name: "View fixed scan" }).waitFor();

        // Ensure lazy LandingSections load before asserting all #hash nav targets exist
        const loadExamplesBtn = page.getByRole("button", { name: "Load workflow examples", exact: true });
        if (await loadExamplesBtn.isVisible().catch(() => false)) {
          await loadExamplesBtn.click().catch(() => {});
        }
        await page.getByRole("heading", { name: "Questions", exact: true }).waitFor();
        await page.getByRole("heading", { name: "Questions", exact: true }).scrollIntoViewIfNeeded().catch(() => {});
        await page.waitForTimeout(300);
        const afterTargets = await page.evaluate(() => {
          const anchors = Array.from(document.querySelectorAll('a[href^="#"]'));
          return anchors.filter((a) => {
            const href = a.getAttribute("href");
            return href && href !== "#" && href !== "#top" && !document.querySelector(href);
          }).map((a) => a.getAttribute("href"));
        });
        assert.deepEqual(afterTargets, [], `${label} dead hash anchors on landing`);
      }

      if (r === "/app/findings") {
        const headline = "Untrusted context github.event.issue.title interpolated in shell run step";
        await page.getByText(headline).first().waitFor();
        await page.getByText(headline).first().click();
        await page.getByText("Rule guidance (not your code)").waitFor();
        await page.keyboard.press("Escape");
      }

      if (r === "/app/artifacts") {
        await page.getByRole("button", { name: "Compute hash from input" }).click();
        await page.getByRole("button", { name: "Verify digest" }).click();
        await page.getByText(/Verified|Matched/i).first().waitFor();
      }

      if (r === "/app/settings") {
        await page.getByRole("heading", { name: "About", exact: true }).waitFor();
        await page.getByText("v1.0.0").waitFor();
        await page.getByRole("button", { name: "Run connection test" }).click();
        await page.getByText("GET /api/health").waitFor();
      }

      // Check accessibility names, empty links, and horizontal overflow on every route
      const checks = await page.evaluate(() => {
        const overflow = document.documentElement.scrollWidth > window.innerWidth + 1;
        const emptyButtons = Array.from(document.querySelectorAll("button, a[href]")).filter((el) => {
          const style = window.getComputedStyle(el);
          if (style.display === "none" || style.visibility === "hidden") return false;
          const txt = (el.textContent || "").trim();
          const aria = (el.getAttribute("aria-label") || el.getAttribute("title") || "").trim();
          const labelledBy = el.getAttribute("aria-labelledby");
          return !txt && !aria && !labelledBy;
        }).map((el) => el.outerHTML.slice(0, 120));
        return { overflow, emptyButtons };
      });
      assert.equal(checks.overflow, false, `${label} horizontal overflow on ${r}`);
      assert.deepEqual(checks.emptyButtons, [], `${label} empty accessible names on ${r}`);
    }

    // Keyboard shortcut check: Ctrl+K opens command palette on console route
    await page.keyboard.press("Control+k");
    await page.getByPlaceholder(/Jump to finding/i).waitFor();
    await page.keyboard.press("Escape");

    // Check mobile viewport overflow on landing and findings
    await page.setViewportSize({ width: 390, height: 844 });
    for (const mr of ["/", "/app", "/app/findings", "/app/settings"]) {
      await page.goto(BASE_URL + mr, { waitUntil: "networkidle" });
      const mobOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      assert.equal(mobOverflow, false, `${label} mobile overflow on ${mr}`);
    }

    assert.deepEqual(consoleErrors, [], `${label} console errors: ${consoleErrors.join(" | ")}`);
    assert.deepEqual(consoleWarnings, [], `${label} console warnings: ${consoleWarnings.join(" | ")}`);
    assert.deepEqual(pageErrors, [], `${label} page errors: ${pageErrors.join(" | ")}`);
    assert.deepEqual(unexpectedRequests, [], `${label} unexpected network errors`);
    assert.ok(landingCls < 0.05, `${label} landing CLS too high: ${landingCls}`);
    console.log(
      `CRAWL_PASS [${label}]: routes=${routes.length} console_errors=0 console_warnings=${consoleWarnings.length} page_errors=0 cls=${landingCls.toFixed(4)}`
    );
  } finally {
    const vid = page.video();
    await context.close();
    if (recordVideo && vid) {
      const rawPath = await vid.path();
      const targetPath = path.join(VIDEO_DIR, "pipelineguard-demo.webm");
      if (fs.existsSync(rawPath)) {
        fs.copyFileSync(rawPath, targetPath);
        if (rawPath !== targetPath) fs.unlinkSync(rawPath);
        console.log(`DEMO_VIDEO_SAVED: ${targetPath}`);
      }
    }
  }
}

const onlyBrowser = process.env.PG_CRAWL_BROWSER || "";
const server = await startPreviewServer();
try {
  if (!onlyBrowser || onlyBrowser === "chromium") {
    const chromeExe = resolveChromiumExecutable();
    const chrom = await chromium.launch({ executablePath: chromeExe, headless: true });
    try {
      await crawlRoutesAndInteractions(chrom, "chromium", { recordVideo: true });
    } finally {
      await chrom.close();
    }
  }

  for (const [name, launcher] of [["firefox", firefox], ["webkit", webkit]]) {
    if (onlyBrowser && onlyBrowser !== name) continue;
    const exe = launcher.executablePath();
    if (!fs.existsSync(exe)) {
      console.log(`SKIP_${name.toUpperCase()}: binary not present at ${exe}`);
      continue;
    }
    const b = await launcher.launch({ headless: true });
    try {
      await crawlRoutesAndInteractions(b, name, { recordVideo: false });
    } finally {
      await b.close();
    }
  }
} finally {
  server.kill();
}
