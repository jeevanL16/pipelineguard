import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { chromium } from "playwright";

const PORT = 4187;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const DASHBOARD_DIR = path.resolve(import.meta.dirname, "..");
const PHASE = process.argv[2] || "r2";
const OUT_ROOT = path.resolve(DASHBOARD_DIR, `docs/screenshots/${PHASE}`);

function resolveChromiumExecutable() {
  const localAppData = process.env.LOCALAPPDATA || "";
  const candidates = [
    path.join(localAppData, "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe"),
    path.join(localAppData, "ms-playwright", "chromium_headless_shell-1243", "chrome-headless-shell-win64", "chrome-headless-shell.exe"),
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

async function measureIsoSvgSection(page, selector) {
  return page.evaluate((sel) => {
    const sec = document.querySelector(sel);
    if (!sec) return { error: `Missing section ${sel}` };

    const svg = sec.querySelector("svg[data-iso-scene]");
    if (!svg || svg.getBoundingClientRect().width === 0) return { hasSvg: false };

    const svgRect = svg.getBoundingClientRect();
    const vbAttr = svg.getAttribute("viewBox") || "0 0 1 1";
    const vb = vbAttr.trim().split(/\s+/).map(Number);
    const vbW = vb[2] || 1;
    const scale = svgRect.width / vbW;

    const labels = Array.from(svg.querySelectorAll("[data-label]"));
    const gates = Array.from(svg.querySelectorAll("[data-gate]"));

    const labelBoxes = labels.map((el) => {
      const r = el.getBoundingClientRect();
      return {
        id: el.getAttribute("data-label"),
        left: r.left,
        right: r.right,
        top: r.top,
        bottom: r.bottom,
        width: r.width,
        height: r.height,
      };
    });

    const gateBoxes = gates.map((el) => {
      const r = el.getBoundingClientRect();
      return {
        id: el.getAttribute("data-gate"),
        left: r.left,
        right: r.right,
        top: r.top,
        bottom: r.bottom,
        width: r.width,
        height: r.height,
      };
    });

    const intersects = (a, b, pad = 0) =>
      a.left + pad < b.right &&
      a.right - pad > b.left &&
      a.top + pad < b.bottom &&
      a.bottom - pad > b.top;

    const labelLabelOverlaps = [];
    for (let i = 0; i < labelBoxes.length; i++) {
      for (let j = i + 1; j < labelBoxes.length; j++) {
        if (intersects(labelBoxes[i], labelBoxes[j], 0.5)) {
          labelLabelOverlaps.push(`${labelBoxes[i].id}<->${labelBoxes[j].id}`);
        }
      }
    }

    // Test label <-> other gate geometry using exact transformed polygon vertices (SAT 2D)
    const ctm = svg.getScreenCTM();
    const toScreenPoly = (rect) => [
      [rect.left, rect.top],
      [rect.right, rect.top],
      [rect.right, rect.bottom],
      [rect.left, rect.bottom],
    ];
    const satIntersect = (polyA, polyB) => {
      for (const poly of [polyA, polyB]) {
        for (let i = 0; i < poly.length; i++) {
          const p1 = poly[i];
          const p2 = poly[(i + 1) % poly.length];
          const nx = -(p2[1] - p1[1]);
          const ny = p2[0] - p1[0];
          const projA = polyA.map(([x, y]) => x * nx + y * ny);
          const projB = polyB.map(([x, y]) => x * nx + y * ny);
          if (Math.max(...projA) <= Math.min(...projB) + 0.5 || Math.max(...projB) <= Math.min(...projA) + 0.5) {
            return false;
          }
        }
      }
      return true;
    };

    const gatePolys = gates.flatMap((gEl) => {
      const gid = gEl.getAttribute("data-gate");
      return Array.from(gEl.querySelectorAll("polygon")).map((p) => {
        const ptsAttr = (p.getAttribute("points") || "").trim().split(/\s+/);
        const pts = ptsAttr.map((pair) => {
          const [sx, sy] = pair.split(",").map(Number);
          const pt = new DOMPoint(sx, sy).matrixTransform(ctm);
          return [pt.x, pt.y];
        });
        return { gid, pts };
      });
    });

    const labelGateOverlaps = [];
    for (const lb of labelBoxes) {
      const lbPoly = toScreenPoly(lb);
      for (const gp of gatePolys) {
        if (lb.id !== gp.gid && satIntersect(lbPoly, gp.pts)) {
          labelGateOverlaps.push(`${lb.id}<->gate:${gp.gid}`);
          break;
        }
      }
    }

    // Check effective label font size
    const labelTextSizes = [];
    for (const el of labels) {
      for (const txt of Array.from(el.querySelectorAll("text"))) {
        const fsAttr = parseFloat(txt.getAttribute("font-size") || getComputedStyle(txt).fontSize);
        const effPx = +(fsAttr * scale).toFixed(2);
        labelTextSizes.push({ id: el.getAttribute("data-label"), text: txt.textContent, effPx });
      }
    }
    const minEffFontPx = Math.min(...labelTextSizes.map((t) => t.effPx));

    // Check overlays inside the panel container do not overlap gates or labels
    const panel = svg.parentElement;
    const panelRect = (panel || svg).getBoundingClientRect();
    const overlayBlocks = Array.from(panel ? panel.children : []).filter(
      (c) => c !== svg && c.getBoundingClientRect().width > 0
    );
    const overlayOverlaps = [];
    for (const ov of overlayBlocks) {
      const or = ov.getBoundingClientRect();
      for (const gb of [...gateBoxes, ...labelBoxes]) {
        if (intersects(or, gb, 1)) {
          overlayOverlaps.push(`${ov.textContent?.slice(0, 22)}<->${gb.id}`);
        }
      }
    }

    // Union content bounding box vs SVG/band bounds
    const allItems = [...labelBoxes, ...gateBoxes, ...overlayBlocks.map((o) => o.getBoundingClientRect())];
    const minL = Math.min(...allItems.map((b) => b.left));
    const maxR = Math.max(...allItems.map((b) => b.right));
    const minT = Math.min(...allItems.map((b) => b.top));
    const maxB = Math.max(...allItems.map((b) => b.bottom));
    const widthFill = +((maxR - minL) / panelRect.width).toFixed(3);
    const heightFill = +((maxB - minT) / panelRect.height).toFixed(3);
    const gapTopPx = +(minT - panelRect.top).toFixed(1);
    const gapBottomPx = +(panelRect.bottom - maxB).toFixed(1);

    // WCAG luminance contrast helper via Canvas pixel parsing (handles color(), oklch, hex, rgb)
    const parseColor = (cssStr) => {
      const c = document.createElement("canvas");
      c.width = 1;
      c.height = 1;
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#000000";
      ctx.fillStyle = cssStr;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
      const lin = (v) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    };
    const contrast = (l1, l2) => +((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2);

    const rs = getComputedStyle(document.documentElement);
    const Lcanvas = parseColor(rs.getPropertyValue("--pg-canvas"));
    const Lpanel = parseColor(rs.getPropertyValue("--pg-panel"));
    const LlineStrong = parseColor(rs.getPropertyValue("--pg-line-strong"));
    const Ltext = parseColor(rs.getPropertyValue("--pg-text"));
    const Lmuted = parseColor(rs.getPropertyValue("--pg-text-muted"));
    const LisoTop = parseColor(rs.getPropertyValue("--pg-iso-top"));

    return {
      hasSvg: true,
      svgW: Math.round(svgRect.width),
      svgH: Math.round(svgRect.height),
      scale: +scale.toFixed(3),
      minEffFontPx,
      labelLabelOverlaps,
      labelGateOverlaps,
      overlayOverlaps,
      widthFill,
      heightFill,
      gapTopPx,
      gapBottomPx,
      contrastMetrics: {
        outlineVsCanvas: contrast(LlineStrong, Lcanvas),
        outlineVsIsoTop: contrast(LlineStrong, LisoTop),
        outlineVsPanel: contrast(LlineStrong, Lpanel),
        titleVsPanel: contrast(Ltext, Lpanel),
        mutedVsPanel: contrast(Lmuted, Lpanel),
      },
    };
  }, selector);
}

function attachNetworkAudit(page, badAssetUrls, pageErrors) {
  page.on("pageerror", (e) => pageErrors.push(`pageerror: ${String(e)}`));
  page.on("console", (m) => {
    if (m.type() === "error") pageErrors.push(`console: ${m.text()}`);
  });
  page.on("request", (req) => {
    const u = req.url();
    if (/three|r3f|Scene3D|HeroGate|GateSequence3D|ArchitectureFlow3D|AttackPath3D|RuleCatalog3D|LedgerChain3D/i.test(u)) {
      badAssetUrls.push(u);
    }
  });
}

const SEED_PIPELINES = [
  { id: 1, pipeline_id: "pipe-release-ci", name: "pipe-release-ci", repository: "https://github.com/org/release-ci", branch: "main", status: "ACTIVE", created_at: "2026-11-22T09:00:00Z" },
  { id: 2, pipeline_id: "pipe-deploy-prod", name: "pipe-deploy-prod", repository: "https://github.com/org/deploy-prod", branch: "main", status: "ACTIVE", created_at: "2026-11-24T10:00:00Z" },
];

const SEED_EVENTS = [
  { id: 1, event_id: "PG-WF-006", pipeline_id: "pipe-release-ci", source: "workflow", event_type: "PG-WF-006", severity: "CRITICAL", risk_score: 96, status: "OPEN", description: "Unsafe pull_request_target checkout executes untrusted PR code.", timestamp: "2026-11-23T11:00:00Z", created_at: "2026-11-23T11:00:00Z" },
  { id: 2, event_id: "PG-WF-001", pipeline_id: "pipe-release-ci", source: "workflow", event_type: "PG-WF-001", severity: "CRITICAL", risk_score: 92, status: "OPEN", description: "Untrusted pull_request.title interpolated inside run shell step.", timestamp: "2026-11-24T12:00:00Z", created_at: "2026-11-24T12:00:00Z" },
  { id: 3, event_id: "PG-WF-005", pipeline_id: "pipe-deploy-prod", source: "workflow", event_type: "PG-WF-005", severity: "HIGH", risk_score: 74, status: "OPEN", description: "Broad write-all workflow token permissions.", timestamp: "2026-11-25T14:00:00Z", created_at: "2026-11-25T14:00:00Z" },
  { id: 4, event_id: "PG-WF-019", pipeline_id: "pipe-deploy-prod", source: "workflow", event_type: "PG-WF-019", severity: "HIGH", risk_score: 52, status: "OPEN", description: "Mutable @v3 action reference requires 40-char commit SHA.", timestamp: "2026-11-26T08:00:00Z", created_at: "2026-11-26T08:00:00Z" },
];

const SEED_RUNS = [
  { id: 1, run_id: "run-104", pipeline_id: 1, branch: "main", status: "FAILED", started_at: "2026-11-25T14:00:00Z", completed_at: "2026-11-25T14:01:12Z", created_at: "2026-11-25T14:00:00Z" },
  { id: 2, run_id: "run-105", pipeline_id: 2, branch: "main", status: "COMPLETED", started_at: "2026-11-26T08:00:00Z", completed_at: "2026-11-26T08:00:44Z", created_at: "2026-11-26T08:00:00Z" },
];

async function routeMockApi(page) {
  await page.route(`${BASE_URL}/api/**`, async (route) => {
    const url = route.request().url();
    if (url.endsWith("/auth/session")) {
      return route.fulfill({ json: { authenticated: false, development_access: true } });
    }
    if (url.endsWith("/health")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "healthy" }) });
    }
    if (url.includes("/pipelines")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(SEED_PIPELINES) });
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

async function runR5Extras(browser) {
  const r5Report = { themes: {}, mobile360: {}, motionNoPref: {}, forcedColors: {}, allBadAssets: [] };
  const APP_ROUTES = [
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

  // 1. Both themes at 1440x900: Landing fold/hero/preview hotspots + all 10 /app/* routes + Artifacts SHA-256
  for (const theme of ["dark", "light"]) {
    const dir = path.join(OUT_ROOT, `1440-${theme}`);
    fs.mkdirSync(dir, { recursive: true });
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    await ctx.addInitScript((t) => localStorage.setItem("pg-theme", t), theme);
    const page = await ctx.newPage();
    await routeMockApi(page);
    const errors = [];
    const badAssets = [];
    attachNetworkAudit(page, badAssets, errors);

    await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(dir, "00-fold.png") });

    const heroRect = await page.evaluate(() => {
      const firstSection = document.querySelector("section");
      const codeHdr = firstSection?.querySelector("code, .pg-code-sm")?.closest("div.border");
      const r = (codeHdr || firstSection)?.getBoundingClientRect();
      return r ? { top: Math.round(r.top), bottom: Math.round(r.bottom) } : null;
    });
    const showFix = page.getByRole("button", { name: /show fix/i });
    await showFix.waitFor({ state: "visible", timeout: 5000 });
    await showFix.click();
    await page.waitForTimeout(1400);
    const sealText = await page.locator("section").first().innerText();
    if (!sealText.includes("Seal") && !sealText.includes("Grade A") && !sealText.includes("Fixed")) {
      throw new Error(`Hero Show fix did not complete on 1440-${theme}: ${sealText.slice(0, 200)}`);
    }
    await page.locator("section").first().screenshot({ path: path.join(dir, "01-hero-fixed.png") });

    const previewLoc = page.locator("#preview");
    await previewLoc.evaluate((el) => window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 80, behavior: "instant" }));
    await page.waitForTimeout(250);
    const hotspots = previewLoc.locator("button[data-hotspot]");
    const spotCount = await hotspots.count();
    if (spotCount !== 3) throw new Error(`Expected 3 hotspots in #preview on 1440-${theme}, found ${spotCount}`);
    for (let i = 0; i < spotCount; i++) {
      await hotspots.nth(i).click();
      await page.waitForTimeout(100);
      const popVisible = await previewLoc.locator('[role="status"]').isVisible();
      if (!popVisible) throw new Error(`Preview hotspot ${i} callout did not open on 1440-${theme}`);
    }
    await previewLoc.screenshot({ path: path.join(dir, "07-preview.png") });

    const rulesLoc = page.locator("#rules");
    await rulesLoc.evaluate((el) => window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 80, behavior: "instant" }));
    await page.waitForTimeout(200);
    await rulesLoc.screenshot({ path: path.join(dir, "06-rules.png") });

    // Check all 10 /app/* routes
    const visitedRoutes = [];
    for (const route of APP_ROUTES) {
      await page.goto(`${BASE_URL}${route}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(200);
      const rootLen = await page.evaluate(() => (document.getElementById("root")?.innerText || "").trim().length);
      if (rootLen < 20) throw new Error(`Route ${route} rendered empty root on ${theme}`);
      if (route === "/app/artifacts") {
        await page.getByRole("button", { name: "Compute hash from input" }).click();
        await page.waitForTimeout(150);
        await page.getByRole("button", { name: "Verify digest" }).click();
        await page.waitForSelector("text=MATCH · PASS", { timeout: 5000 });
        await page.waitForTimeout(200);
        await page.screenshot({ path: path.join(dir, "10-artifacts.png") });
      }
      visitedRoutes.push(route);
    }

    r5Report.themes[theme] = { heroRect, visitedRoutes, errors, badAssets };
    r5Report.allBadAssets.push(...badAssets);
    if (errors.length > 0 || badAssets.length > 0) {
      throw new Error(`R5 ${theme} route check failed: ${JSON.stringify({ errors, badAssets })}`);
    }
    await ctx.close();
  }

  // 2. 360x800 mobile overflow check across /, /app, /app/findings, /app/artifacts, /app/pipelines
  {
    const ctx = await browser.newContext({ viewport: { width: 360, height: 800 }, deviceScaleFactor: 1 });
    await ctx.addInitScript(() => localStorage.setItem("pg-theme", "dark"));
    const page = await ctx.newPage();
    await routeMockApi(page);
    const errors = [];
    const badAssets = [];
    attachNetworkAudit(page, badAssets, errors);
    for (const route of ["/", "/app", "/app/findings", "/app/artifacts", "/app/pipelines"]) {
      await page.goto(`${BASE_URL}${route}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(200);
      const m = await page.evaluate(() => ({
        overflow: document.documentElement.scrollWidth > window.innerWidth,
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        svgScenes: Array.from(document.querySelectorAll("svg[data-iso-scene]")).filter(
          (el) => el.getBoundingClientRect().width > 0
        ).length,
      }));
      r5Report.mobile360[route] = m;
      if (m.overflow || (route === "/" && m.svgScenes > 0)) {
        throw new Error(`R5 360px check failed on ${route}: ${JSON.stringify(m)}`);
      }
    }
    r5Report.allBadAssets.push(...badAssets);
    if (errors.length > 0 || badAssets.length > 0) throw new Error(`R5 360px errors: ${JSON.stringify(errors)}`);
    await ctx.close();
  }

  // 3. Normal motion (no-preference) replay & Forced colors ("active") checks
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, reducedMotion: "no-preference" });
    await ctx.addInitScript(() => localStorage.setItem("pg-theme", "dark"));
    const page = await ctx.newPage();
    await routeMockApi(page);
    const errors = [];
    attachNetworkAudit(page, [], errors);
    await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
    await page.locator("#how-it-works").scrollIntoViewIfNeeded();
    await page.getByRole("button", { name: /show sequence again/i }).click();
    await page.waitForTimeout(300);
    r5Report.motionNoPref = { errors, replayClicked: true };
    if (errors.length > 0) throw new Error(`R5 no-preference motion failed: ${errors.join("; ")}`);
    await ctx.close();
  }

  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, forcedColors: "active" });
    const page = await ctx.newPage();
    await routeMockApi(page);
    const errors = [];
    attachNetworkAudit(page, [], errors);
    await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
    await page.goto(`${BASE_URL}/app`, { waitUntil: "networkidle" });
    const textLen = await page.evaluate(() => document.body.innerText.trim().length);
    r5Report.forcedColors = { errors, textLen };
    if (errors.length > 0 || textLen < 50) throw new Error(`R5 forcedColors failed: ${JSON.stringify({ errors, textLen })}`);
    await ctx.close();
  }

  return r5Report;
}

async function run() {
  fs.mkdirSync(OUT_ROOT, { recursive: true });
  const server = await startPreviewServer();
  const executablePath = resolveChromiumExecutable();
  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
  });

  const MATRIX = [
    { name: "1440-light", width: 1440, height: 900, theme: "light", expectSvg: true },
    { name: "1440-dark", width: 1440, height: 900, theme: "dark", expectSvg: true },
    { name: "1024-light", width: 1024, height: 768, theme: "light", expectSvg: true },
    { name: "1024-dark", width: 1024, height: 768, theme: "dark", expectSvg: true },
    { name: "768-dark", width: 768, height: 1024, theme: "dark", expectSvg: false },
  ];

  const report = {};

  try {
    for (const cfg of MATRIX) {
      const dir = path.join(OUT_ROOT, cfg.name);
      fs.mkdirSync(dir, { recursive: true });
      const ctx = await browser.newContext({
        viewport: { width: cfg.width, height: cfg.height },
        deviceScaleFactor: 1,
        reducedMotion: "reduce",
      });
      await ctx.addInitScript((t) => localStorage.setItem("pg-theme", t), cfg.theme);
      const page = await ctx.newPage();
      await page.route(`${BASE_URL}/api/**`, (route) =>
        route.fulfill({ status: 200, contentType: "application/json", body: "[]" })
      );
      const errors = [];
      page.on("pageerror", (e) => errors.push(String(e)));
      page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

      await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
      await page.waitForTimeout(250);

      const scenesToCheck = [
        { selector: "#architecture", file: "05-architecture.png" },
        { selector: "#how-it-works", file: "04-how-it-works.png" },
        { selector: "#incidents", file: "02-incidents.png" },
      ];

      const secMetrics = {};
      for (const sc of scenesToCheck) {
        const loc = page.locator(sc.selector);
        await loc.evaluate((el) => {
          window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 80, behavior: "instant" });
        });
        await page.waitForTimeout(250);
        await loc.screenshot({ path: path.join(dir, sc.file) });
        const m = await measureIsoSvgSection(page, sc.selector);
        secMetrics[sc.selector] = m;

        if (cfg.expectSvg) {
          if (
            !m.hasSvg ||
            m.labelLabelOverlaps.length > 0 ||
            m.labelGateOverlaps.length > 0 ||
            m.overlayOverlaps.length > 0 ||
            m.minEffFontPx < 12 ||
            m.widthFill < 0.7 ||
            m.heightFill < 0.55 ||
            m.gapTopPx > 120 ||
            m.gapBottomPx > 120 ||
            m.contrastMetrics.outlineVsCanvas < 3 ||
            m.contrastMetrics.outlineVsIsoTop < 3 ||
            m.contrastMetrics.titleVsPanel < 4.5 ||
            m.contrastMetrics.mutedVsPanel < 4.5
          ) {
            throw new Error(`Section 7 gate failed (${sc.selector}) on ${cfg.name}: ${JSON.stringify(m)}`);
          }
        } else if (m.hasSvg) {
          throw new Error(`Expected flat fallback below 1024px (${sc.selector}) on ${cfg.name}`);
        }
      }

      report[cfg.name] = { ...secMetrics, errors };

      if (errors.length > 0) {
        throw new Error(`Console errors on ${cfg.name}: ${errors.join("; ")}`);
      }
      if (cfg.expectSvg) {
        // Test Architecture interactive popover, trace, and Flat toggle
        await page.locator('#architecture svg[data-iso-scene] [data-label="detect"]').click();
        await page.waitForTimeout(100);
        const popoverVisible = await page.locator('#architecture [role="region"]').isVisible();
        if (!popoverVisible) {
          throw new Error(`Detect gate popover did not open on ${cfg.name}`);
        }
        if (cfg.name === "1440-light" || cfg.name === "1440-dark") {
          await page.getByRole("button", { name: "Trace a finding" }).click();
          await page.waitForTimeout(150);
          await page.locator("#architecture").screenshot({ path: path.join(dir, "05-architecture-trace.png") });
        }
        await page.getByRole("button", { name: /^flat$/i }).click();
        await page.waitForTimeout(100);
        const flatHasSvg = await page.locator("#architecture svg[data-iso-scene]").count();
        if (flatHasSvg !== 0) throw new Error(`Flat toggle still rendered SVG on ${cfg.name}`);

        // Test Incident "With guard" toggle blocks at PG-WF-019
        const incLoc = page.locator("#incidents");
        await incLoc.evaluate((el) => {
          window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 80, behavior: "instant" });
        });
        await page.getByRole("button", { name: "With guard" }).click();
        await page.waitForTimeout(150);
        const guardText = await incLoc.innerText();
        if (!guardText.includes("PG-WF-019")) {
          throw new Error(`Incident With guard mode missing PG-WF-019 on ${cfg.name}`);
        }
        if (cfg.name === "1440-light" || cfg.name === "1440-dark" || cfg.name === "1024-dark") {
          await incLoc.screenshot({ path: path.join(dir, "02-incidents-guard.png") });
        }
      } else {
        // Below 1024px must show Flat list cleanly with zero horizontal scroll
        const flatVisible = await page.locator("#architecture button").count();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
        if (flatVisible < 15 || overflow) {
          throw new Error(`768 Flat view check failed: buttons=${flatVisible}, overflow=${overflow}`);
        }
      }

      await ctx.close();
    }

    if (PHASE === "r5") {
      report.r5Extras = await runR5Extras(browser);
    }

    fs.writeFileSync(path.join(OUT_ROOT, "report.json"), JSON.stringify(report, null, 2));
    console.log("ISO_GATES_OK:", JSON.stringify(report, null, 2));
  } finally {
    await browser.close();
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(server.pid), "/t", "/f"], { stdio: "ignore" });
    } else {
      server.kill("SIGTERM");
    }
  }
}

run().catch((e) => {
  console.error("ISO_GATES_FAILED:", e);
  process.exit(1);
});
