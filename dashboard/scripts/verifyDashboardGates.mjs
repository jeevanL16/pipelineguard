import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { chromium } from "playwright";

const PORT = 4188;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const DASHBOARD_DIR = path.resolve(import.meta.dirname, "..");
const PHASE = process.argv[2] || "d0";
const STRICT = process.argv.includes("--strict") || PHASE !== "d0";
const OUT_ROOT = path.resolve(DASHBOARD_DIR, `docs/screenshots/${PHASE}`);

const ROUTES = [
  { key: "01-overview", path: "/app" },
  { key: "02-findings", path: "/app/findings" },
  { key: "03-incidents", path: "/app/incidents" },
  { key: "04-workflows", path: "/app/workflows" },
  { key: "05-secrets", path: "/app/secrets" },
  { key: "06-artifacts", path: "/app/artifacts" },
  { key: "07-pipelines", path: "/app/pipelines" },
  { key: "08-runs", path: "/app/runs" },
  { key: "09-audit", path: "/app/audit" },
  { key: "10-settings", path: "/app/settings" },
];

const MATRIX = [
  { name: "1440-dark", width: 1440, height: 900, theme: "dark" },
  { name: "1440-light", width: 1440, height: 900, theme: "light" },
  { name: "1024-dark", width: 1024, height: 768, theme: "dark" },
  { name: "1024-light", width: 1024, height: 768, theme: "light" },
  { name: "768-dark", width: 768, height: 1024, theme: "dark" },
  { name: "768-light", width: 768, height: 1024, theme: "light" },
  { name: "360-dark", width: 360, height: 800, theme: "dark" },
  { name: "360-light", width: 360, height: 800, theme: "light" },
];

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
  const child = spawn(
    process.platform === "win32" ? "npx.cmd" : "npx",
    ["vite", "preview", "--port", String(PORT), "--host", "127.0.0.1", "--strictPort"],
    { cwd: DASHBOARD_DIR, stdio: ["ignore", "pipe", "pipe"], shell: process.platform === "win32" }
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

// Deterministic non-placeholder seed records matching services/api.ts Zod contracts
const now = Date.now();
const daysAgoIso = (d) => new Date(now - d * 86_400_000).toISOString();
const minsAgoIso = (m) => new Date(now - m * 60_000).toISOString();

const SEED_PIPELINES = [
  { id: 1, pipeline_id: "pipe-payments-api", name: "pipe-payments-api", repository: "https://github.com/org/payments-api", branch: "main", status: "ACTIVE", created_at: daysAgoIso(14) },
  { id: 2, pipeline_id: "pipe-auth-service", name: "pipe-auth-service", repository: "https://github.com/org/auth-service", branch: "main", status: "ACTIVE", created_at: daysAgoIso(12) },
  { id: 3, pipeline_id: "pipe-data-pipeline", name: "pipe-data-pipeline", repository: "https://github.com/org/data-pipeline", branch: "main", status: "ACTIVE", created_at: daysAgoIso(9) },
  { id: 4, pipeline_id: "pipe-frontend-app", name: "pipe-frontend-app", repository: "https://github.com/org/frontend-app", branch: "main", status: "ACTIVE", created_at: daysAgoIso(6) },
  { id: 5, pipeline_id: "pipe-release-ci", name: "pipe-release-ci", repository: "https://github.com/org/release-ci", branch: "main", status: "ACTIVE", created_at: daysAgoIso(5) },
];

const SEED_EVENTS = [
  {
    id: 1,
    event_id: "EVT-PG-002",
    pipeline_id: "pipe-payments-api",
    source: "secret",
    event_type: "PG-SEC-001",
    severity: "CRITICAL",
    risk_score: 92,
    status: "OPEN",
    description: 'AWS Access Key ID pattern detected at deploy.yml line 14: run: echo "AWS_ACCESS_KEY_ID=AKIA***"',
    timestamp: daysAgoIso(2),
    created_at: daysAgoIso(2),
  },
  {
    id: 2,
    event_id: "PG-WF-006",
    pipeline_id: "pipe-auth-service",
    source: "workflow",
    event_type: "PG-WF-006",
    severity: "CRITICAL",
    risk_score: 84,
    status: "OPEN",
    description: "Pwn-request: pull_request_target workflow checks out untrusted PR head ref at pr-check.yml line 12: ref: ${{ github.event.pull_request.head.sha }}",
    timestamp: daysAgoIso(2),
    created_at: daysAgoIso(2),
  },
  {
    id: 3,
    event_id: "PG-WF-005",
    pipeline_id: "pipe-data-pipeline",
    source: "workflow",
    event_type: "PG-WF-005",
    severity: "HIGH",
    risk_score: 71,
    status: "OPEN",
    description: "Workflow declares top-level permissions: write-all in ingest.yml line 5.",
    timestamp: daysAgoIso(2),
    created_at: daysAgoIso(2),
  },
  {
    id: 4,
    event_id: "PG-WF-019",
    pipeline_id: "pipe-frontend-app",
    source: "workflow",
    event_type: "PG-WF-019",
    severity: "MEDIUM",
    risk_score: 58,
    status: "OPEN",
    description: "Third-party action referenced by mutable tag @v3 at build.yml line 10: uses: vendor/deploy-action@v3",
    timestamp: daysAgoIso(2),
    created_at: daysAgoIso(2),
  },
  {
    id: 5,
    event_id: "PG-ART-001",
    pipeline_id: "pipe-release-ci",
    source: "artifact",
    event_type: "PG-ART-001",
    severity: "HIGH",
    risk_score: 78,
    status: "RESOLVED",
    description: "Artifact SHA-256 digest mismatch cleared after re-signing release bundle.",
    timestamp: daysAgoIso(3),
    created_at: daysAgoIso(3),
  },
];

const SEED_RUNS = [
  { id: 1, run_id: "run-201", pipeline_id: 1, branch: "main", status: "FAILED", started_at: daysAgoIso(2), completed_at: daysAgoIso(2), created_at: daysAgoIso(2) },
  { id: 2, run_id: "run-202", pipeline_id: 2, branch: "main", status: "FAILED", started_at: daysAgoIso(1), completed_at: daysAgoIso(1), created_at: daysAgoIso(1) },
  { id: 3, run_id: "run-203", pipeline_id: 3, branch: "main", status: "COMPLETED", started_at: minsAgoIso(180), completed_at: minsAgoIso(178), created_at: minsAgoIso(180) },
  { id: 4, run_id: "run-204", pipeline_id: 5, branch: "main", status: "COMPLETED", started_at: minsAgoIso(25), completed_at: minsAgoIso(24), created_at: minsAgoIso(25) },
];

const SEED_AUDIT = [
  { id: 1, event_id: "PG-WF-005", previous_status: "OPEN", new_status: "INVESTIGATING", actor: "j.patel", changed_at: minsAgoIso(3) },
  { id: 2, event_id: "PG-ART-001", previous_status: "OPEN", new_status: "RESOLVED", actor: "ci-bot", changed_at: minsAgoIso(41) },
  { id: 3, event_id: "EVT-PG-002", previous_status: null, new_status: "OPEN", actor: "scanner", changed_at: daysAgoIso(2) },
];

const ROUTES_FOR_PHASE =
  PHASE === "d2"
    ? ROUTES.filter((r) => r.key === "01-overview")
    : PHASE === "d3"
    ? ROUTES.filter((r) => ["02-findings", "03-incidents", "07-pipelines"].includes(r.key))
    : PHASE === "d4"
    ? ROUTES.filter((r) => ["04-workflows", "05-secrets", "06-artifacts", "08-runs", "09-audit", "10-settings"].includes(r.key))
    : ROUTES;

async function routeMockApi(page) {
  await page.route(`${BASE_URL}/api/**`, async (route) => {
    const url = route.request().url();
    if (url.endsWith("/auth/session")) {
      return route.fulfill({ json: { authenticated: false, development_access: true } });
    }
    if (url.endsWith("/health")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "healthy", service: "pipelineguard" }) });
    }
    if (url.endsWith("/test")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ message: "Connection verified", backend: "PipelineGuard FastAPI" }) });
    }
    if (url.includes("/pipelines")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_PIPELINES) });
    }
    if (url.includes("/audit-logs")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_AUDIT) });
    }
    if (url.includes("/events") && route.request().method() === "PATCH") {
      const body = route.request().postDataJSON();
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...SEED_EVENTS[0], status: body?.status || "RESOLVED" }) });
    }
    if (url.includes("/events")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_EVENTS) });
    }
    if (url.includes("/runs")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_RUNS) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });
}

async function measureRoute(page, routeKey) {
  return page.evaluate((key) => {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const scrollW = document.documentElement.scrollWidth;
    const overflow = scrollW > vw;

    const toRgb = (cssStr) => {
      const c = document.createElement("canvas");
      c.width = 1;
      c.height = 1;
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#000000";
      ctx.fillStyle = cssStr;
      ctx.fillRect(0, 0, 1, 1);
      return Array.from(ctx.getImageData(0, 0, 1, 1).data).slice(0, 3);
    };
    const lum = ([r, g, b]) => {
      const lin = (v) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    };
    const contrast = (c1, c2) => {
      const l1 = lum(c1);
      const l2 = lum(c2);
      return +((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2);
    };

    const rs = getComputedStyle(document.documentElement);
    const primaryRgb = toRgb(rs.getPropertyValue("--pg-primary"));
    const textRgb = toRgb(rs.getPropertyValue("--pg-text"));
    const mutedRgb = toRgb(rs.getPropertyValue("--pg-text-muted"));
    const canvasRgb = toRgb(rs.getPropertyValue("--pg-canvas"));
    const panelRgb = toRgb(rs.getPropertyValue("--pg-panel"));
    const lineStrongRgb = toRgb(rs.getPropertyValue("--pg-line-strong"));

    const primaryButtons = [];
    for (const btn of Array.from(document.querySelectorAll("button, a[role='button']"))) {
      const r = btn.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const bg = toRgb(getComputedStyle(btn).backgroundColor);
      const dist = Math.hypot(bg[0] - primaryRgb[0], bg[1] - primaryRgb[1], bg[2] - primaryRgb[2]);
      if (dist < 18) {
        primaryButtons.push((btn.innerText || btn.getAttribute("aria-label") || "unnamed").trim().slice(0, 40));
      }
    }

    let minFontPx = 999;
    const smallFonts = [];
    for (const el of Array.from(document.querySelectorAll("main p, main span, main a, main button, main td, main th, main label, main h1, main h2, main h3, main div"))) {
      if (el.closest(".sr-only") || el.closest("svg")) continue;
      const hasDirectText = Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim().length > 0);
      if (!hasDirectText) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      const fsPx = parseFloat(getComputedStyle(el).fontSize);
      if (fsPx < minFontPx) minFontPx = +fsPx.toFixed(2);
      if (fsPx < 12) {
        smallFonts.push({ text: el.textContent.trim().slice(0, 28), fs: +fsPx.toFixed(2) });
      }
    }

    const clippedWithoutTitle = [];
    for (const el of Array.from(document.querySelectorAll("main *"))) {
      const cs = getComputedStyle(el);
      if (cs.textOverflow === "ellipsis" && el.scrollWidth > el.clientWidth + 1) {
        if (!el.getAttribute("title") && !el.closest("[title]") && !el.closest("tr, button")) {
          clippedWithoutTitle.push(el.textContent?.trim().slice(0, 32));
        }
      }
    }

    let overviewFold = null;
    if (key === "01-overview" && vw >= 1024) {
      const openBtn = Array.from(document.querySelectorAll("button")).find((b) => /open evidence/i.test(b.innerText || ""));
      const openRect = openBtn ? openBtn.getBoundingClientRect() : null;
      const needsPanel = Array.from(document.querySelectorAll("h2")).find((h) => /needs attention/i.test(h.innerText || ""))?.closest("section, div");
      const firstRow = needsPanel?.querySelector("tr, [data-featured-row], button");
      const firstRowRect = firstRow ? firstRow.getBoundingClientRect() : null;
      const hasRunRiskChart = !!document.querySelector(".recharts-wrapper, [data-run-risk-chart]");
      overviewFold = {
        viewportH: vh,
        hasOpenEvidenceButton: !!openBtn,
        openEvidenceBottomPx: openRect ? Math.round(openRect.bottom) : null,
        openEvidenceAboveFold: openRect ? openRect.bottom <= vh : false,
        firstItemBottomPx: firstRowRect ? Math.round(firstRowRect.bottom) : null,
        hasRunRiskChart,
      };
    }

    return {
      vw,
      vh,
      scrollW,
      overflow,
      primaryButtonCount: primaryButtons.length,
      primaryButtons,
      minFontPx: minFontPx === 999 ? 0 : minFontPx,
      smallFontsCount: smallFonts.length,
      smallFonts: smallFonts.slice(0, 5),
      clippedWithoutTitle,
      contrast: {
        textVsCanvas: contrast(textRgb, canvasRgb),
        textVsPanel: contrast(textRgb, panelRgb),
        mutedVsCanvas: contrast(mutedRgb, canvasRgb),
        mutedVsPanel: contrast(mutedRgb, panelRgb),
        lineStrongVsCanvas: contrast(lineStrongRgb, canvasRgb),
        lineStrongVsPanel: contrast(lineStrongRgb, panelRgb),
      },
      overviewFold,
    };
  }, routeKey);
}

async function runD5ExtendedGates(browser) {
  const out = {};

  // 1. Focus ring visibility on Tab + Findings table keyboard navigation
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    await ctx.addInitScript(() => localStorage.setItem("pg-theme", "dark"));
    const page = await ctx.newPage();
    await routeMockApi(page);
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

    await page.goto(`${BASE_URL}/app`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("[data-featured-row]", { timeout: 10000 });
    const openBtn = page.getByRole("button", { name: "Open evidence" });
    await openBtn.focus();
    // Simulate keyboard navigation so :focus-visible engages natively in Chromium
    await page.keyboard.press("Tab");
    const focusInfo = await page.evaluate(() => {
      const el = document.activeElement;
      if (!el) return null;
      const cs = getComputedStyle(el);
      return {
        tag: el.tagName,
        text: (el.textContent || "").trim().slice(0, 32),
        outlineStyle: cs.outlineStyle,
        outlineWidth: cs.outlineWidth,
      };
    });

    await page.goto(`${BASE_URL}/app/findings`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("table tbody tr", { timeout: 10000 });
    await page.keyboard.press("j");
    await page.keyboard.press("Enter");
    await page.waitForSelector("[role='dialog']", { timeout: 5000 });
    await page.keyboard.press("Escape");
    await page.waitForSelector("[role='dialog']", { state: "detached", timeout: 2500 });

    // Artifacts MATCH & MISMATCH with 12-char digest copy buttons
    await page.goto(`${BASE_URL}/app/artifacts`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("button:has-text('Compute hash from input')", { timeout: 10000 });
    await page.getByRole("button", { name: "Compute hash from input" }).click();
    await page.getByRole("button", { name: "Verify digest" }).click();
    await page.waitForSelector("text=MATCH · PASS", { timeout: 5000 });
    await page.waitForTimeout(150);
    await page.screenshot({ path: path.join(OUT_ROOT, "1440-dark", "06-artifacts-match.png") });

    await page.fill("#artifact-expected-hash", "0".repeat(64));
    await page.getByRole("button", { name: "Verify digest" }).click();
    await page.waitForSelector("text=MISMATCH · BLOCK", { timeout: 5000 });
    const copyBtns = await page.locator("button:has-text('Copy')").count();
    await page.screenshot({ path: path.join(OUT_ROOT, "1440-dark", "06-artifacts-mismatch.png") });

    out.focusAndInteractive = { focusInfo, findingsKeyboardOk: true, artifactsCopyBtnCount: copyBtns, errors };
    if (errors.length > 0 || !focusInfo || focusInfo.outlineStyle === "none" || copyBtns < 2) {
      throw new Error(`D5 focus/interactive gate failed: ${JSON.stringify(out.focusAndInteractive)}`);
    }
    await ctx.close();
  }

  // 2. Empty state (IsoEmptyGate) + Error state (Try again + Request ID)
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    await ctx.addInitScript(() => localStorage.setItem("pg-theme", "dark"));
    const page = await ctx.newPage();
    await page.route(`${BASE_URL}/api/**`, async (route) => {
      const url = route.request().url();
      if (url.endsWith("/auth/session")) {
        return route.fulfill({ json: { authenticated: false, development_access: true } });
      }
      if (url.endsWith("/health")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "healthy", service: "pipelineguard" }) });
      }
      if (url.includes("/pipelines")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_PIPELINES) });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    });
    await page.goto(`${BASE_URL}/app/runs`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("text=No runs recorded", { timeout: 10000 });
    const hasEmptyGateSvg = (await page.locator('main svg[width="120"]').count()) > 0;
    await page.screenshot({ path: path.join(OUT_ROOT, "1440-dark", "11-empty-runs.png") });
    await ctx.close();

    // Error state check
    const errCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    await errCtx.addInitScript(() => localStorage.setItem("pg-theme", "dark"));
    const errPage = await errCtx.newPage();
    await errPage.route(`${BASE_URL}/api/**`, async (route) => {
      const url = route.request().url();
      if (url.endsWith("/auth/session")) {
        return route.fulfill({ json: { authenticated: false, development_access: true } });
      }
      if (url.endsWith("/events")) {
        return route.fulfill({
          status: 500,
          contentType: "application/json",
          headers: { "X-Request-Id": "req-d5-test" },
          body: JSON.stringify({ detail: "Simulated database outage" }),
        });
      }
      if (url.includes("/pipelines")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_PIPELINES) });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    });
    await errPage.goto(`${BASE_URL}/app`, { waitUntil: "domcontentloaded" });
    await errPage.waitForSelector("[role='alert']", { timeout: 10000 });
    const alertText = await errPage.locator("[role='alert']").innerText();
    await errPage.screenshot({ path: path.join(OUT_ROOT, "1440-dark", "12-error-state.png") });
    await errCtx.close();

    out.emptyAndError = { hasEmptyGateSvg, alertText };
    if (!hasEmptyGateSvg || !alertText.includes("Try again") || !alertText.includes("Request ID:")) {
      throw new Error(`D5 empty/error gate failed: ${JSON.stringify(out.emptyAndError)}`);
    }
  }

  // 3. Delayed data load CLS check on Overview
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    await ctx.addInitScript(() => {
      localStorage.setItem("pg-theme", "dark");
      window.__pgCls = 0;
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) window.__pgCls += entry.value;
        }
      }).observe({ type: "layout-shift", buffered: true });
    });
    const page = await ctx.newPage();
    await page.route(`${BASE_URL}/api/**`, async (route) => {
      const url = route.request().url();
      if (url.endsWith("/auth/session")) {
        return route.fulfill({ json: { authenticated: false, development_access: true } });
      }
      await new Promise((r) => setTimeout(r, 150));
      if (url.endsWith("/health")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "healthy", service: "pipelineguard" }) });
      }
      if (url.includes("/pipelines")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_PIPELINES) });
      }
      if (url.includes("/audit-logs")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_AUDIT) });
      }
      if (url.includes("/events")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_EVENTS) });
      }
      if (url.includes("/runs")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_RUNS) });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    });
    await page.goto(`${BASE_URL}/app`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("[data-featured-row]", { timeout: 10000 });
    await page.waitForTimeout(300);
    const cls = await page.evaluate(() => +(window.__pgCls || 0).toFixed(4));
    out.delayedLoadCls = cls;
    if (cls > 0.1) {
      throw new Error(`D5 delayed load CLS too high: ${cls}`);
    }
    await ctx.close();
  }

  // 4. Reduced motion & Forced colors
  for (const spec of [
    { name: "reducedMotion", opts: { reducedMotion: "reduce" } },
    { name: "forcedColors", opts: { forcedColors: "active" } },
  ]) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, ...spec.opts });
    await ctx.addInitScript(() => localStorage.setItem("pg-theme", "dark"));
    const page = await ctx.newPage();
    await routeMockApi(page);
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

    for (const r of ["/app", "/app/findings", "/app/pipelines", "/app/artifacts"]) {
      await page.goto(`${BASE_URL}${r}`, { waitUntil: "domcontentloaded" });
      await page.waitForSelector("main", { timeout: 10000 });
      await page.waitForTimeout(150);
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    out[spec.name] = { overflow, errors };
    if (overflow || errors.length > 0) {
      throw new Error(`D5 ${spec.name} gate failed: ${JSON.stringify(out[spec.name])}`);
    }
    await ctx.close();
  }

  return out;
}

async function run() {
  fs.mkdirSync(OUT_ROOT, { recursive: true });
  const server = await startPreviewServer();
  const executablePath = resolveChromiumExecutable();
  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
  });

  const report = { phase: PHASE, strict: STRICT, configs: {} };

  try {
    for (const cfg of MATRIX) {
      const dir = path.join(OUT_ROOT, cfg.name);
      fs.mkdirSync(dir, { recursive: true });
      const ctx = await browser.newContext({
        viewport: { width: cfg.width, height: cfg.height },
        deviceScaleFactor: 1,
      });
      await ctx.addInitScript((t) => localStorage.setItem("pg-theme", t), cfg.theme);
      const page = await ctx.newPage();
      await routeMockApi(page);

      const pageErrors = [];
      page.on("pageerror", (e) => pageErrors.push(String(e)));
      page.on("console", (m) => {
        if (m.type() === "error") pageErrors.push(m.text());
      });

      const cfgRes = {};
      for (const rt of ROUTES_FOR_PHASE) {
        const errBefore = pageErrors.length;
        await page.goto(`${BASE_URL}${rt.path}`, { waitUntil: "domcontentloaded" });
        await page.waitForSelector("main", { timeout: 10000 });
        await page.waitForTimeout(260);
        await page.screenshot({ path: path.join(dir, `${rt.key}.png`) });
        const m = await measureRoute(page, rt.key);
        const routeErrors = pageErrors.slice(errBefore);
        cfgRes[rt.key] = { ...m, errors: routeErrors };

        if (STRICT) {
          if (m.overflow) throw new Error(`${cfg.name} ${rt.key} overflowed (${m.scrollW} > ${m.vw})`);
          if (m.primaryButtonCount > 1) throw new Error(`${cfg.name} ${rt.key} has ${m.primaryButtonCount} primary buttons: ${m.primaryButtons.join(", ")}`);
          if (m.minFontPx > 0 && m.minFontPx < 12) throw new Error(`${cfg.name} ${rt.key} minFontPx=${m.minFontPx} (${JSON.stringify(m.smallFonts)})`);
          if (m.contrast.textVsCanvas < 4.5 || m.contrast.mutedVsCanvas < 4.5 || m.contrast.lineStrongVsCanvas < 3) {
            throw new Error(`${cfg.name} ${rt.key} contrast failed: ${JSON.stringify(m.contrast)}`);
          }
          if (rt.key === "01-overview" && cfg.name.startsWith("1440-")) {
            if (!m.overviewFold?.openEvidenceAboveFold) {
              throw new Error(`${cfg.name} Overview failed above-fold gate: ${JSON.stringify(m.overviewFold)}`);
            }
            if (m.overviewFold?.hasRunRiskChart) {
              throw new Error(`${cfg.name} Overview rendered line chart with < 5 date points`);
            }
          }
          if (routeErrors.length > 0) throw new Error(`${cfg.name} ${rt.key} errors: ${routeErrors.join("; ")}`);
        }
      }

      if (STRICT && cfg.name === "1440-dark" && ROUTES_FOR_PHASE.some((r) => r.key === "01-overview")) {
        await page.goto(`${BASE_URL}/app`, { waitUntil: "domcontentloaded" });
        await page.waitForSelector("[data-featured-row]", { timeout: 10000 });
        await page.keyboard.press("j");
        await page.keyboard.press("j");
        await page.keyboard.press("k");
        await page.keyboard.press("Enter");
        await page.waitForSelector("[role='dialog']", { timeout: 5000 });
        await page.keyboard.press("Escape");
        await page.waitForSelector("[role='dialog']", { state: "detached", timeout: 2500 });
        cfgRes.keyboardNavOk = true;
      }

      report.configs[cfg.name] = cfgRes;
      await ctx.close();
    }

    if (PHASE === "d5") {
      report.d5Extended = await runD5ExtendedGates(browser);
    }

    fs.writeFileSync(path.join(OUT_ROOT, "report.json"), JSON.stringify(report, null, 2));
    console.log("DASHBOARD_GATES_OK");
  } finally {
    await browser.close();
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(server.pid), "/t", "/f"], { stdio: "ignore" });
    } else {
      server.kill("SIGTERM");
    }
  }
}

run().catch((err) => {
  console.error("DASHBOARD_GATES_FAILED:", err);
  process.exit(1);
});
