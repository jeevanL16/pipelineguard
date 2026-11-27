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
      await page.route("http://127.0.0.1:8000/api/**", (route) =>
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
