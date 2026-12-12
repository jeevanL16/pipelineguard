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
const skipAxe = process.argv.includes("--screenshots-only");
const selectedEngine = process.argv.find((argument) => argument.startsWith("--engine="))?.split("=")[1];
if (selectedEngine && (!motion || !["chromium", "firefox", "webkit"].includes(selectedEngine))) {
  throw new Error("Use --motion --engine=chromium, --engine=firefox, or --engine=webkit");
}
if (skipAxe && selectedEngine !== "firefox") throw new Error("Use --screenshots-only with the Firefox matrix");
const destination = resolve(dashboard, motion ? "../docs/ui-motion" : releaseMatrix ? "../docs/ui-after" : "../audit/after");
const allRoutes = [
  ["landing", "/"], ["overview", "/app"],
  ...["findings", "incidents", "workflows", "secrets", "artifacts", "pipelines", "runs", "audit", "settings"]
    .map((name) => [name, `/app/${name}`]),
];
const routes = releaseMatrix ? allRoutes.filter(([name]) => ["landing", "overview", "findings", "pipelines"].includes(name)) : allRoutes;
const sizes = releaseMatrix || motion ? [[390, 844], [768, 960], [1024, 900], [1440, 900]] : [[360, 800], [768, 960], [1280, 900], [1920, 1080]];
const themes = ["dark", "light"];
const port = Number(process.env.PG_VISUAL_PORT || (motion ? 4186 : 4187));
const base = `http://127.0.0.1:${port}`;
const executablePath = [
  process.env.PG_CHROME_PATH,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
].find((path) => path && existsSync(path));

async function ready(page, path) {
  const response = await page.goto(base + path);
  assert.equal(response?.status(), 200, path);
  await page.getByRole("heading", { level: 1 }).first().waitFor();
  if (path === "/") {
    await page.getByRole("region", { name: "Sample scan", exact: true }).waitFor();
    const deferred = page.getByRole("button", { name: "Load workflow examples", exact: true });
    if (await deferred.isVisible()) {
      await deferred.click({ timeout: 2000 }).catch(() => {
        // The viewport observer may have started the same import as the button.
      });
    }
    await page.getByRole("heading", { name: "Questions", exact: true }).waitFor();
    await page.waitForFunction(() => document.querySelectorAll(".pg-flow-edges path").length === 11);
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  await page.getByRole("main").getByRole("heading", { level: 1 }).first().waitFor();
}

async function capture(browser, engine, width, height, theme, reduced = "reduce") {
  const context = await browser.newContext({
    viewport: { width, height },
    colorScheme: theme,
    reducedMotion: reduced,
  });
  const page = await context.newPage();
  const engineRoot = engine === "Chromium" ? destination : join(destination, engine.toLowerCase());
  const folder = join(engineRoot, motion ? `${width}-${theme}-${reduced}` : `${width}-${theme}`);
  await mkdir(folder, { recursive: true });
  const results = [];
  let errors = [];
  let warnings = [];
  let external = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (["http:", "https:"].includes(url.protocol) && url.origin !== base) external.push(url.origin);
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
    if (message.type() === "warning") warnings.push(message.text());
  });
  try {
    for (const [name, path] of routes) {
      errors = [];
      warnings = [];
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
      if (!skipAxe) await page.addScriptTag({ content: axe.source });
      const scanAccessibility = () => page.evaluate(async () => {
        const { violations } = await window.axe.run(document, {
          iframes: false,
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
        });
        return violations.map(({ id, impact, nodes }) => ({
          id, impact, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })),
        }));
      });
      let review = skipAxe ? [] : await scanAccessibility();
      let initialLandmarkReview;
      if (engine === "WebKit" && review.length && review.every(({ id }) =>
        id === "landmark-one-main" || id === "page-has-heading-one")) {
        // WebKit sometimes returns both findings despite exposing the visible landmarks.
        // Confirm the rendered landmark and preserve the first report beside the second scan.
        await page.getByRole("main").getByRole("heading", { level: 1 }).first().waitFor();
        await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        initialLandmarkReview = review;
        review = await scanAccessibility();
      }
      await page.screenshot({ path: join(folder, name + ".png"), fullPage: true, animations: "disabled" });
      results.push({ name, path, ...layout, overflow: layout.width > width, errors, warnings, external: [...new Set(external)], axeAudited: !skipAxe, violations: review, initialLandmarkReview });
      if (releaseMatrix && width === 1440 && theme === "dark" && name === "landing") {
        const evidence = join(destination, "evidence");
        await mkdir(evidence, { recursive: true });
        await page.locator("#playground").evaluate((element) => {
          window.scrollTo(0, window.scrollY + element.getBoundingClientRect().top - 80);
        });
        await page.screenshot({ path: join(evidence, "playground.png"), animations: "disabled" });
      }
    }
    console.log(`${engine} ${width} ${theme} ${reduced}: ${results.length} routes captured${skipAxe ? " (no axe run)" : " and audited"}`);
    return { engine, width, height, theme, reduced, results };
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
    await check("Flow stages support keyboard and scrubber selection", async () => {
      const flows = await page.locator(".pg-flow").all();
      assert.equal(flows.length, 3);
      for (const graph of flows) {
        const nodes = graph.locator(".pg-flow-node");
        await nodes.first().press("ArrowRight");
        assert.equal(await nodes.nth(1).getAttribute("aria-current"), "step");
        assert.ok(await nodes.nth(1).evaluate((node) => node === document.activeElement && node.matches(":focus-visible")));
        await graph.getByRole("slider", { name: "Scrub stages" }).press("End");
        assert.equal(await nodes.last().getAttribute("aria-current"), "step");
      }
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
    await check("Flow graphs have distinct payloads, connected stages, and legible labels", async () => {
      for (const width of [390, 768, 1024, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const problems = await page.locator(".pg-flow-map").evaluateAll((flows, viewportWidth) => flows.flatMap((flow) => {
          const grid = flow.querySelector(".pg-flow-nodes");
          const buttons = [...grid.querySelectorAll(".pg-flow-node")];
          const payloads = buttons.map((button) => button.querySelector(".pg-flow-payload").innerHTML);
          const paths = [...flow.querySelectorAll(".pg-flow-edges path")];
          const errors = [];
          if (new Set(payloads).size !== buttons.length || !buttons.length) errors.push("duplicate or missing payload");
          if (getComputedStyle(grid).gridTemplateColumns.split(" ").length !== (viewportWidth <= 768 ? 1 : buttons.length)) {
            errors.push("wrong flow direction");
          }
          if (paths.length !== buttons.length - 1 || paths.some((path) => !/^M.+ Q.+ L.+ Q.+ L/.test(path.getAttribute("d")) || path.getTotalLength() < 20)) {
            errors.push("missing rounded connectors");
          }
          for (const button of buttons) {
            for (const label of button.querySelectorAll("strong, .pg-flow-summary, .pg-flow-payload")) {
              const box = label.getBoundingClientRect();
              const inner = button.getBoundingClientRect();
              if (parseFloat(getComputedStyle(label).fontSize) < 12 || box.top < inner.top + 4 ||
                box.left < inner.left + 4 || box.right > inner.right - 4 || box.bottom > inner.bottom - 4 ||
                label.scrollWidth > label.clientWidth + 1) errors.push(label.textContent);
            }
          }
          return errors;
        }), width);
        assert.deepEqual(problems, [], `${width}px: ${problems}`);
      }
      await page.setViewportSize({ width: 1280, height: 900 });
    });
    await check("Reduced motion and manual diagram navigation", async () => {
      const diagram = page.locator("#architecture figure");
      assert.ok(await diagram.getByRole("button", { name: "Play", exact: true }).isDisabled());
      await diagram.getByRole("slider", { name: "Scrub stages" }).press("Home");
      await diagram.getByRole("button", { name: "Next stage" }).click();
      assert.match(await diagram.locator(".pg-flow-status").innerText(), /Stage 2 of 6/);
      assert.equal(await diagram.locator(".pg-flow-map").getAttribute("data-playing"), "false");
      await page.setViewportSize({ width: 360, height: 800 });
      assert.ok(await diagram.getByRole("list", { name: "Detection to triage stages" }).isVisible());
    });
    await check("Diagram playback pauses on hover and in a hidden tab", async () => {
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.emulateMedia({ reducedMotion: "no-preference" });
      const diagram = page.locator("#architecture figure");
      const svg = diagram.locator(".pg-flow-nodes");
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
  `from seed import seed; seed(); import uvicorn; uvicorn.run("app.main:app", host="127.0.0.1", port=${port}, server_header=False, access_log=False)`,
], {
  cwd: resolve(dashboard, "../backend"), windowsHide: true, stdio: ["ignore", "ignore", "pipe"],
  env: {
    ...process.env, PIPELINEGUARD_ENV: "development", PIPELINEGUARD_LOOPBACK_ACCESS: "true",
    PIPELINEGUARD_DEMO_MODE: "true", PIPELINEGUARD_SERVE_DASHBOARD: "true",
    PIPELINEGUARD_ALLOWED_ORIGINS: base,
    PIPELINEGUARD_ALLOWED_HOSTS: "127.0.0.1", PIPELINEGUARD_ALERT_ENABLED: "false",
    PG_VISUAL_PORT: String(port),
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
  const extras = [];
  const componentsOnly = process.argv.includes("--components-only");
  async function captureMatrix(engineBrowser, name, batchSize) {
    for (let offset = 0; offset < requests.length; offset += batchSize) {
      const batch = requests.slice(offset, offset + batchSize);
      matrices.push(...await Promise.all(batch.map((args) => capture(engineBrowser, name, ...args))));
    }
  }

  if (!componentsOnly && (!selectedEngine || selectedEngine === "chromium")) await captureMatrix(browser, "Chromium", 4);
  if (motion && !componentsOnly) {
    for (const [name, engine] of [["Firefox", firefox], ["WebKit", webkit]]) {
      if (selectedEngine && selectedEngine !== name.toLowerCase()) continue;
      if (!existsSync(engine.executablePath())) {
        extras.push({ name, status: "Unavailable" });
        continue;
      }
      const extra = await engine.launch(name === "Firefox" && !skipAxe ? { firefoxUserPrefs: {
        "gfx.webrender.software": true,
        "layers.acceleration.disabled": true,
      } } : {});
      try {
        const version = extra.version();
        if (name === "Firefox") assert.ok(parseInt(version, 10) >= 159, `Firefox ${version} is below 159`);
        await captureMatrix(extra, name, name === "Firefox" && !skipAxe ? 1 : 3);
        extras.push({ name, version, status: "Captured", axeAudited: !skipAxe });
      } catch (error) {
        extras.push({ name, status: "Failed", error: error.stack || error.message });
      } finally {
        await extra.close();
      }
    }
  }
  const components = motion ? (selectedEngine ? [] : await exerciseMotion(browser, base, destination, ready))
    : releaseMatrix ? [] : await exerciseComponents(browser);
  const reportName = selectedEngine ? `report-${selectedEngine}${skipAxe ? "-screenshots" : ""}.json` : motion && componentsOnly ? "report-interactions.json" : "report.json";
  await writeFile(join(destination, reportName), JSON.stringify({ components, matrices, extras }, null, 2));
  if (extras.length) console.log(JSON.stringify(extras, null, 2));
  console.log(JSON.stringify(components, null, 2));
  const failures = matrices.flatMap(({ engine, width, theme, reduced, results }) =>
    results.filter(({ overflow, errors, violations, external, gaps, runningAnimations }) => (reduced === "reduce" && runningAnimations) || overflow || errors.length ||
      violations.length || external.length || gaps.length)
      .map(({ name, overflow, errors, violations, external, gaps, runningAnimations }) => ({ engine, width, theme, reduced, name, overflow, errors, violations, external, gaps, runningAnimations }))
  );
  if (failures.length) console.error(JSON.stringify(failures, null, 2));
  if (failures.length || components.some(({ passed }) => !passed) || extras.some(({ status }) => status !== "Captured")) process.exitCode = 1;
} finally {
  await browser?.close();
  if (server.pid && server.exitCode === null) {
    server.kill();
    await new Promise((resolve) => server.once("exit", resolve));
  }
  for (const file of ["audit.db", "audit.db-wal", "audit.db-shm"]) await rm(join(temp, file), { force: true });
  await rmdir(temp);
}
