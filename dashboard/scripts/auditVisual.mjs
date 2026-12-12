import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, rm, rmdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import axe from "axe-core";
import { chromium, firefox, webkit } from "playwright";
import { exerciseMotion } from "./motionVisual.mjs";

const dashboard = resolve(import.meta.dirname, "..");
const motion = process.argv.includes("--motion");
const releaseMatrix = process.argv.includes("--release-matrix");
const destination = resolve(dashboard, motion ? "../docs/ui-motion" : releaseMatrix ? "../docs/ui-after" : "../audit/after");
const allRoutes = [
  ["landing", "/"], ["overview", "/app"],
  ...["findings", "incidents", "workflows", "secrets", "artifacts", "pipelines", "runs", "audit", "settings"]
    .map((name) => [name, `/app/${name}`]),
];
const routes = releaseMatrix ? allRoutes.filter(([name]) => ["landing", "overview", "findings", "pipelines"].includes(name)) : allRoutes;
const sizes = releaseMatrix || motion ? [[390, 844], [768, 960], [1024, 900], [1440, 900]] : [[360, 800], [768, 960], [1280, 900], [1920, 1080]];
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
    await page.getByRole("region", { name: "Sample output" }).waitFor();
    const deferred = page.getByRole("button", { name: "Load workflow examples", exact: true });
    if (await deferred.isVisible()) {
      await deferred.click({ timeout: 2000 }).catch(() => {
        // The viewport observer may have started the same import as the button.
      });
    }
    await page.getByRole("heading", { name: "Questions", exact: true }).waitFor();
    const preview = page.locator("#preview img");
    await preview.scrollIntoViewIfNeeded();
    await preview.evaluate((img) => img.decode());
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
}

async function capture(browser, width, height, theme, reduced = "reduce") {
  const context = await browser.newContext({
    viewport: { width, height },
    colorScheme: theme,
    reducedMotion: reduced,
  });
  const page = await context.newPage();
  const folder = join(destination, motion ? `${width}-${theme}-${reduced}` : `${width}-${theme}`);
  await mkdir(folder, { recursive: true });
  const results = [];
  let errors = [];
  let external = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (["http:", "https:"].includes(url.protocol) && url.origin !== base) external.push(url.origin);
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" || (motion && message.type() === "warning")) errors.push(message.text());
  });
  try {
    for (const [name, path] of routes) {
      errors = [];
      external = [];
      await ready(page, path);
      const layout = await page.evaluate(() => ({
        width: document.documentElement.scrollWidth,
        runningAnimations: document.getAnimations().filter(({ playState }) => playState === "running").length,
        height: document.documentElement.scrollHeight,
        gaps: Array.from(document.querySelectorAll(".pg-landing main > section, .pg-landing-band > section")).flatMap((section, index, sections) => {
          if (index === 0) return [];
          const gap = section.getBoundingClientRect().top - sections[index - 1].getBoundingClientRect().bottom;
          return gap > 96 ? [Math.round(gap)] : [];
        }),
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
      results.push({ name, path, ...layout, overflow: layout.width > width, errors, external: [...new Set(external)], violations: review });
      if (releaseMatrix && width === 1440 && theme === "dark" && name === "landing") {
        const evidence = join(destination, "evidence");
        await mkdir(evidence, { recursive: true });
        await page.locator("#playground").evaluate((element) => {
          window.scrollTo(0, window.scrollY + element.getBoundingClientRect().top - 80);
        });
        await page.screenshot({ path: join(evidence, "playground.png"), animations: "disabled" });
      }
    }
    console.log(`${width} ${theme}: ${results.length} routes captured and audited`);
    return { width, height, theme, reduced, results };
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
    await check("Flat diagrams have distinct objects, legible labels, and safe bounds", async () => {
      for (const width of [390, 768, 1024, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        const problems = await page.locator(".pg-stage-flow").evaluateAll((flows) => flows.flatMap((flow) => {
          const icons = [...flow.querySelectorAll("svg")].map((svg) => svg.innerHTML);
          const errors = [];
          if (new Set(icons).size !== icons.length || icons.length < 4) errors.push("duplicate stage object");
          const svgBounds = [...flow.querySelectorAll("svg")].map((svg) => svg.getBoundingClientRect());
          for (const [index, button] of [...flow.querySelectorAll("button")].entries()) {
            for (const label of button.querySelectorAll("strong, .pg-stage-caption, .pg-stage-detail")) {
              const box = label.getBoundingClientRect();
              const inner = button.getBoundingClientRect();
              if (parseFloat(getComputedStyle(label).fontSize) < 12 || box.top < svgBounds[index].bottom ||
                box.left < inner.left + 4 || box.right > inner.right - 4 || box.bottom > inner.bottom - 4 ||
                label.scrollWidth > label.clientWidth + 1) errors.push(label.textContent);
            }
          }
          return errors;
        }));
        assert.deepEqual(problems, [], `${width}px: ${problems}`);
      }
      await page.setViewportSize({ width: 1280, height: 900 });
    });
    await check("Reduced motion and manual diagram navigation", async () => {
      const diagram = page.locator("#architecture figure");
      assert.ok(await diagram.getByRole("button", { name: "Play", exact: true }).isDisabled());
      await diagram.getByRole("button", { name: "Next stage" }).click();
      assert.match(await diagram.locator(".pg-scene-toolbar").innerText(), /Stage 2 of 6/);
      assert.equal(await diagram.locator(".pg-stage-flow").getAttribute("data-playing"), "false");
      await page.setViewportSize({ width: 360, height: 800 });
      assert.ok(await diagram.getByRole("list", { name: "PipelineGuard architecture stages" }).isVisible());
    });
    await check("Diagram playback pauses on hover and in a hidden tab", async () => {
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.emulateMedia({ reducedMotion: "no-preference" });
      const diagram = page.locator("#architecture figure");
      const svg = diagram.locator(".pg-stage-flow");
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
    if (!releaseMatrix) await check("Deleting a pipeline removes events, runs, and audit rows in All pipelines", async () => {
      const pipelineId = "pipe-frontend-app";
      const auditEvent = "EVT-PG-004";
      const api = async (route) => {
        const response = await page.request.get(base + "/api/" + route);
        assert.equal(response.status(), 200);
        return response.json();
      };
      const pipeline = (await api("pipelines")).find((row) => row.pipeline_id === pipelineId);
      assert.ok(pipeline);
      assert.ok((await api("events")).some((row) => row.pipeline_id === pipelineId));
      assert.ok((await api("runs")).some((row) => row.pipeline_id === pipeline.id));
      assert.ok((await api("audit-logs")).some((row) => row.event_id === auditEvent));

      await ready(page, "/app/pipelines");
      await page.getByRole("button", { name: `Delete pipeline ${pipelineId}` }).click();
      const deleted = page.waitForResponse((response) =>
        response.request().method() === "DELETE" && response.url().endsWith(`/api/pipelines/${pipelineId}`));
      await page.getByRole("dialog", { name: "Delete pipeline connection" }).getByRole("button", { name: "Delete pipeline", exact: true }).click();
      assert.equal((await deleted).status(), 200);
      await page.getByRole("dialog", { name: "Delete pipeline connection" }).waitFor({ state: "detached" });
      await page.getByRole("button", { name: `Delete pipeline ${pipelineId}` }).waitFor({ state: "detached" });
      assert.ok(!(await api("events")).some((row) => row.pipeline_id === pipelineId));
      assert.ok(!(await api("runs")).some((row) => row.pipeline_id === pipeline.id));
      assert.ok(!(await api("audit-logs")).some((row) => row.event_id === auditEvent));
      assert.ok((await api("events")).length > 0);
      assert.ok((await api("runs")).length > 0);
      for (const route of ["findings", "runs", "audit"]) {
        await ready(page, "/app/" + route);
        assert.equal(await page.getByText(pipelineId, { exact: true }).count(), 0);
        assert.equal(await page.getByText(auditEvent, { exact: true }).count(), 0);
      }
    });
  } finally {
    await context.close();
  }
  return results;
}

const temp = await mkdtemp(join(tmpdir(), "pg-visual-"));
const python = process.env.PG_VISUAL_PYTHON || (process.platform === "win32" ? "python" : "python3");
const server = spawn(python, motion ? ["-c", "import runpy; runpy.run_path('../dashboard/scripts/motionFixtures.py', run_name='__main__')"] : ["-c",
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
  const requests = sizes.flatMap(([width, height]) => themes.flatMap((theme) =>
    (motion ? ["reduce", "no-preference"] : ["reduce"]).map((preference) => [width, height, theme, preference])));
  const matrices = [];
  if (!process.argv.includes("--components-only")) {
    for (let offset = 0; offset < requests.length; offset += 4) {
      matrices.push(...await Promise.all(requests.slice(offset, offset + 4).map((args) => capture(browser, ...args))));
    }
  }
  const extras = [];
  for (const [name, engine] of [["Firefox", firefox], ["WebKit", webkit]]) {
    if (!motion) break;
    if (!existsSync(engine.executablePath())) {
      extras.push({ name, status: "Unavailable" });
      continue;
    }
    const extra = await engine.launch();
    try {
      const page = await extra.newPage({ reducedMotion: "reduce" });
      await ready(page, "/");
      await ready(page, "/app");
      extras.push({ name, status: "Passed" });
    } finally {
      await extra.close();
    }
  }
  const components = motion ? await exerciseMotion(browser, base, destination, ready) : releaseMatrix ? [] : await exerciseComponents(browser);
  await writeFile(join(destination, "report.json"), JSON.stringify({ components, matrices, extras }, null, 2));
  console.log(JSON.stringify(components, null, 2));
  const failures = matrices.flatMap(({ width, theme, reduced, results }) =>
    results.filter(({ overflow, errors, violations, external, gaps, runningAnimations }) => (reduced === "reduce" && runningAnimations) || overflow || errors.length ||
      violations.length || external.length || gaps.length)
      .map(({ name, overflow, errors, violations, external, gaps, runningAnimations }) => ({ width, theme, reduced, name, overflow, errors, violations, external, gaps, runningAnimations }))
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
