import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, rm, rmdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import axe from "axe-core";
import { chromium } from "playwright";

const dashboard = resolve(import.meta.dirname, "..");
const destination = resolve(dashboard, "../audit/after");
const routes = [
  ["landing", "/"], ["overview", "/app"],
  ...["findings", "incidents", "workflows", "secrets", "artifacts", "pipelines", "runs", "audit", "settings"]
    .map((name) => [name, `/app/${name}`]),
];
const sizes = [[360, 800], [768, 960], [1280, 900], [1920, 1080]];
const themes = ["dark", "light"];
const base = "http://127.0.0.1:4186";
const executablePath = [
  process.env.PG_CHROME_PATH,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
].find((path) => path && existsSync(path));

async function ready(page, path) {
  const response = await page.goto(base + path);
  assert.equal(response?.status(), 200, path);
  await page.getByRole("heading", { level: 1 }).first().waitFor();
  if (path === "/") {
    const deferred = page.locator(".pg-lower-loading");
    if (await deferred.count()) await deferred.first().scrollIntoViewIfNeeded().catch(() => {});
    await page.getByRole("heading", { name: "Questions", exact: true }).waitFor();
    const preview = page.locator("#preview img");
    await preview.scrollIntoViewIfNeeded();
    await preview.evaluate((img) => img.decode());
  } else if (path === "/app") {
    await page.waitForLoadState("networkidle");
    const chart = page.locator("[data-run-risk-chart]");
    if (await chart.count()) {
      await chart.scrollIntoViewIfNeeded();
      await chart.locator("svg.recharts-surface").first().waitFor();
    }
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
}

async function capture(browser, width, height, theme) {
  const context = await browser.newContext({
    viewport: { width, height },
    colorScheme: theme,
    reducedMotion: "reduce",
  });
  const page = await context.newPage();
  const folder = join(destination, `${width}-${theme}`);
  await mkdir(folder, { recursive: true });
  const results = [];
  let errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  try {
    for (const [name, path] of routes) {
      errors = [];
      await ready(page, path);
      const layout = await page.evaluate(() => ({
        width: document.documentElement.scrollWidth,
        height: document.documentElement.scrollHeight,
      }));
      await page.screenshot({ path: join(folder, name + ".png"), fullPage: true, animations: "disabled" });
      await page.addScriptTag({ content: axe.source });
      const review = await page.evaluate(async () => {
        const { violations } = await window.axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
        });
        return violations.map(({ id, impact, nodes }) => ({
          id, impact, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })),
        }));
      });
      results.push({ name, path, ...layout, overflow: layout.width > width, errors, violations: review });
    }
    console.log(`${width} ${theme}: ${results.length} routes captured and audited`);
    return { width, height, theme, results };
  } finally {
    await context.close();
  }
}

async function exerciseComponents(browser) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: "reduce" });
  const page = await context.newPage();
  const results = [];
  const check = async (name, run) => {
    try {
      await run();
      results.push({ name, passed: true });
    } catch (error) {
      results.push({ name, passed: false, error: error.message });
    }
  };

  try {
    await ready(page, "/");
    await check("Accordion keyboard control", async () => {
      const questions = page.locator("#faq");
      const first = questions.getByRole("button").first();
      const second = questions.getByRole("button").nth(1);
      await first.focus();
      await page.keyboard.press("Enter");
      assert.equal(await first.getAttribute("aria-expanded"), "true");
      await second.focus();
      await page.keyboard.press("Space");
      assert.equal(await first.getAttribute("aria-expanded"), "false");
      assert.equal(await second.getAttribute("aria-expanded"), "true");
    });
    await check("Incident tabs keyboard selection", async () => {
      const tabs = page.locator("#incidents").getByRole("tab");
      await tabs.first().press("ArrowRight");
      await page.locator('#incidents [role="tab"][aria-selected="true"]')
        .filter({ hasText: "Secret written to logs" }).waitFor();
    });
    await check("Repository modal traps and restores focus", async () => {
      const opener = page.locator(".pg-hero").getByRole("button", { name: "Connect repository" });
      await opener.focus();
      await page.keyboard.press("Enter");
      const dialog = page.getByRole("dialog", { name: "Connect repository" });
      await dialog.waitFor();
      for (const key of ["Tab", "Tab", "Tab", "Shift+Tab", "Shift+Tab"]) {
        await page.keyboard.press(key);
        assert.ok(await dialog.evaluate((el) => el.contains(document.activeElement)), key);
      }
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
      await opener.evaluate((el) => { if (el !== document.activeElement) throw new Error("Focus did not return to the opener"); });
    });
    await check("Playground findings select and scroll to source lines", async () => {
      const playground = page.locator("#playground");
      const input = playground.getByRole("textbox");
      const original = await input.inputValue();
      await input.fill("# workflow comment\n".repeat(48) + original);
      const finding = playground.getByRole("button", { name: /PG-WF-019/ }).first();
      await page.waitForTimeout(450);
      await finding.click();
      const selection = await input.evaluate((el) => ({
        text: el.value.slice(el.selectionStart, el.selectionEnd), scroll: el.scrollTop,
      }));
      assert.match(selection.text, /uses/);
      assert.ok(selection.scroll > 0);
      assert.equal(await playground.locator("[data-active-line]").count(), 1);
    });
    await check("SVG callout bounds, anchor dots, and text", async () => {
      const errors = await page.locator("[data-iso-scene]").evaluateAll((scenes) => scenes.flatMap((scene) => {
        const issues = [];
        const viewport = scene.getBoundingClientRect();
        const callouts = [...scene.querySelectorAll("[data-scene-callout]")];
        const boxes = callouts.map((rect) => rect.getBoundingClientRect());
        const solids = [...scene.querySelectorAll("[data-scene-geometry]")].map((node) => node.getBoundingClientRect());
        const overlaps = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
        const contains = (outer, inner) => inner.left >= outer.left - 1 && inner.right <= outer.right + 1 &&
          inner.top >= outer.top - 1 && inner.bottom <= outer.bottom + 1;
        boxes.forEach((box, index) => {
          if (!contains(viewport, box) || solids.some((solid) => overlaps(box, solid)) ||
            boxes.some((other, later) => index < later && overlaps(box, other))) issues.push(["overlap", index]);
          const label = callouts[index].parentElement;
          if ([...label.querySelectorAll("text")].some((text) => text.textContent.trim() &&
            !contains(box, text.getBoundingClientRect()))) issues.push(["text", index]);
          if (!contains(solids[index], label.querySelector("circle").getBoundingClientRect())) issues.push(["anchor", index]);
        });
        for (const box of solids) if (!contains(viewport, box)) issues.push(["clipped solid"]);
        return issues.map((issue) => [scene.dataset.isoScene, ...issue]);
      }));
      assert.deepEqual(errors, []);
    });
    await check("Reduced motion and manual diagram navigation", async () => {
      const diagram = page.locator("#architecture figure");
      assert.ok(await diagram.getByRole("button", { name: "Play", exact: true }).isDisabled());
      await diagram.getByRole("button", { name: "Next stage" }).click();
      assert.match(await diagram.locator(".pg-scene-toolbar").innerText(), /Stage 2 of 6/);
      assert.equal(await diagram.locator("[data-iso-scene]").getAttribute("data-playing"), "false");
      await page.setViewportSize({ width: 360, height: 800 });
      assert.ok(await diagram.getByRole("list", { name: "PipelineGuard architecture stages" }).isVisible());
    });
    await check("Diagram playback pauses on hover and in a hidden tab", async () => {
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.emulateMedia({ reducedMotion: "no-preference" });
      const diagram = page.locator("#architecture figure");
      const svg = diagram.locator("[data-iso-scene]");
      await svg.scrollIntoViewIfNeeded();
      await diagram.getByRole("button", { name: "Play", exact: true }).click();
      await diagram.locator('[data-playing="true"]').waitFor();
      await svg.hover();
      await diagram.locator('[data-playing="false"]').waitFor();
      await page.mouse.move(0, 0);
      await diagram.locator('[data-playing="true"]').waitFor();
      await page.evaluate(() => {
        Object.defineProperty(document, "hidden", { value: true, configurable: true });
        document.dispatchEvent(new Event("visibilitychange"));
      });
      await diagram.locator('[data-playing="false"]').waitFor();
      await page.evaluate(() => {
        delete document.hidden;
        document.dispatchEvent(new Event("visibilitychange"));
      });
      await diagram.getByRole("button", { name: "Pause", exact: true }).click();
      await page.emulateMedia({ reducedMotion: "reduce" });
    });
    await check("Console skip link and keyboard command menu", async () => {
      await page.setViewportSize({ width: 1280, height: 900 });
      await ready(page, "/app/findings");
      await page.keyboard.press("Tab");
      assert.equal(await page.evaluate(() => document.activeElement.textContent.trim()), "Skip to content");
      await page.keyboard.press("Enter");
      await page.keyboard.press("Control+k");
      const dialog = page.getByRole("dialog");
      await dialog.waitFor();
      assert.ok(await dialog.evaluate((el) => el.contains(document.activeElement)));
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
    });
    await check("Browser back restores workflow filters", async () => {
      await ready(page, "/app/workflows");
      const filter = page.getByRole("button", { name: "High", exact: true });
      await filter.click();
      await page.getByRole("link", { name: "Runs", exact: true }).click();
      await page.getByRole("heading", { name: "Runs", exact: true }).waitFor();
      await page.goBack();
      await page.getByRole("button", { name: "High", pressed: true }).waitFor();
      assert.match(page.url(), /severity=HIGH/);
    });
  } finally {
    await context.close();
  }
  return results;
}

const temp = await mkdtemp(join(tmpdir(), "pg-visual-"));
const python = process.env.PG_VISUAL_PYTHON || (process.platform === "win32" ? "python" : "python3");
const server = spawn(python, ["-c",
  'from seed import seed; seed(); import uvicorn; uvicorn.run("app.main:app", host="127.0.0.1", port=4186, server_header=False, access_log=False)',
], {
  cwd: resolve(dashboard, "../backend"), windowsHide: true, stdio: ["ignore", "ignore", "pipe"],
  env: {
    ...process.env, PIPELINEGUARD_ENV: "development", PIPELINEGUARD_LOOPBACK_ACCESS: "true",
    PIPELINEGUARD_DEMO_MODE: "true", PIPELINEGUARD_SERVE_DASHBOARD: "true",
    PIPELINEGUARD_ALLOWED_ORIGINS: base,
    PIPELINEGUARD_ALLOWED_HOSTS: "127.0.0.1", PIPELINEGUARD_ALERT_ENABLED: "false",
    DATABASE_URL: "sqlite:///" + join(temp, "audit.db").replaceAll("\\", "/"),
  },
});
let browser;
let serverError = "";
server.stderr.on("data", (chunk) => { serverError += chunk.toString(); });
server.on("error", (error) => { serverError += error.message; });

try {
  for (let n = 0; n < 60; n++) {
    if (await fetch(base + "/api/health").then((response) => response.ok).catch(() => false)) break;
    if (server.exitCode !== null || n === 59) throw new Error("Local API could not start. " + serverError.slice(-1000));
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  browser = await chromium.launch({ executablePath });
  await mkdir(destination, { recursive: true });
  const components = await exerciseComponents(browser);
  const matrices = process.argv.includes("--components-only") ? [] : await Promise.all(sizes.flatMap(
    ([width, height]) => themes.map((theme) => capture(browser, width, height, theme))
  ));
  await writeFile(join(destination, "report.json"), JSON.stringify({ components, matrices }, null, 2));
  console.log(JSON.stringify(components, null, 2));
  const failures = matrices.flatMap(({ width, theme, results }) =>
    results.filter(({ overflow, errors, violations }) => overflow || errors.length ||
      violations.some(({ impact }) => impact === "serious" || impact === "critical"))
      .map(({ name, overflow, errors, violations }) => ({ width, theme, name, overflow, errors, violations }))
  );
  if (failures.length) console.error(JSON.stringify(failures, null, 2));
  if (failures.length || components.some(({ passed }) => !passed)) process.exitCode = 1;
} finally {
  await browser?.close();
  if (server.pid && server.exitCode === null) {
    server.kill();
    await new Promise((resolve) => server.once("exit", resolve));
  }
  for (const file of ["audit.db", "audit.db-wal", "audit.db-shm"]) await rm(join(temp, file), { force: true });
  await rmdir(temp);
}
