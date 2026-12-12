import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import axe from "axe-core";

async function checkAxe(page) {
  await page.addScriptTag({ content: axe.source });
  const issues = await page.evaluate(async () => (await window.axe.run(document, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
  })).violations.map(({ id, nodes }) => ({ id, selectors: nodes.map(({ target }) => target) })));
  assert.deepEqual(issues, []);
}

async function byKeyboard(page, locator, key = "Enter") {
  await locator.focus();
  assert.ok(await locator.evaluate((node) => node === document.activeElement && node.matches(":focus-visible")));
  await page.keyboard.press(key);
}

export async function exerciseMotion(browser, base, destination, ready) {
  const results = [];
  const videos = join(destination, "videos");
  await mkdir(videos, { recursive: true });
  for (const name of ["landing", "console"]) {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      colorScheme: "dark",
      permissions: ["clipboard-read", "clipboard-write"],
      recordVideo: { dir: videos, size: { width: 960, height: 600 } },
    });
    await context.addInitScript(() => {
      window.pgPerf = { cls: 0, tasks: [] };
      for (const type of ["layout-shift", "longtask"]) {
        try {
          new PerformanceObserver((entries) => {
            for (const entry of entries.getEntries()) {
              if (type === "layout-shift" && !entry.hadRecentInput) window.pgPerf.cls += entry.value;
              if (type === "longtask") window.pgPerf.tasks.push(entry.duration);
            }
          }).observe({ type });
        } catch { /* unsupported observer */ }
      }
    });
    const page = await context.newPage();
    const video = page.video();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (entry) => { if (["error", "warning"].includes(entry.type())) errors.push(entry.text()); });
    let metrics;
    let failure;
    try {
      if (name === "landing") {
        const cdp = await context.newCDPSession(page);
        await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
        await ready(page, "/");
        await page.getByRole("region", { name: "Sample scan", exact: true }).ariaSnapshot()
          .then((snapshot) => writeFile(join(destination, "sample.aria.yml"), snapshot));
        const incident = page.locator("#incidents figure");
        const incidentMap = incident.locator(".pg-flow-map");
        const status = incident.getByRole("status");
        const packet = incident.locator(".pg-flow-edges circle");
        await incident.locator(".pg-flow-nodes").scrollIntoViewIfNeeded();
        const start = await packet.evaluate((node) => getComputedStyle(node).transform);
        await page.evaluate(() => { window.pgPerf.tasks.length = 0; });
        await byKeyboard(page, incident.getByRole("button", { name: "Play", exact: true }));
        await page.waitForFunction((initial) =>
          getComputedStyle(document.querySelector("#incidents .pg-flow-edges circle")).transform !== initial, start);
        await status.filter({ hasText: "Stage 2 of 4" }).waitFor();
        const activeTasks = await page.evaluate(() => [...window.pgPerf.tasks]);
        await byKeyboard(page, incident.getByRole("button", { name: "Pause", exact: true }));
        await incidentMap.locator("xpath=self::*[@data-playing='false']").waitFor();
        await byKeyboard(page, incident.getByRole("button", { name: "Previous stage" }));
        await byKeyboard(page, incident.getByRole("button", { name: "Next stage" }));

        const guard = page.getByRole("button", { name: "With guard", exact: true });
        await byKeyboard(page, guard);
        assert.equal(await guard.getAttribute("aria-pressed"), "true");
        await incident.getByText(/BLOCK.*PG-WF-019/).waitFor();
        await byKeyboard(page, incident.getByRole("button", { name: "Play", exact: true }));
        await status.filter({ hasText: "Stage 2 of 4" }).waitFor();
        await incidentMap.locator("xpath=self::*[@data-playing='false']").waitFor();
        assert.equal(await incident.locator('.pg-flow-edges path[data-complete="true"]').count(), 1);
        await page.screenshot({ path: join(destination, "guard-block.png"), animations: "disabled" });
        await byKeyboard(page, page.getByRole("button", { name: "Without guard", exact: true }));

        let keyboardSnapshot = "";
        for (const [section, file] of [["incidents", "compromise"], ["how-it-works", "repository"], ["architecture", "architecture"]]) {
          const graph = page.locator(`#${section} .pg-flow`);
          const nodes = graph.locator(".pg-flow-node");
          const map = graph.locator(".pg-flow-map");
          const slider = graph.getByRole("slider", { name: "Scrub stages" });
          const play = graph.getByRole("button", { name: "Play", exact: true });
          const pause = graph.getByRole("button", { name: "Pause", exact: true });
          await map.scrollIntoViewIfNeeded();
          await byKeyboard(page, play);
          await map.locator("xpath=self::*[@data-playing='true']").waitFor();
          await byKeyboard(page, pause);
          await map.locator("xpath=self::*[@data-playing='false']").waitFor();
          await byKeyboard(page, nodes.first(), "ArrowRight");
          assert.equal(await nodes.nth(1).getAttribute("aria-current"), "step");
          assert.ok(await nodes.nth(1).evaluate((node) => node.matches(":focus-visible") && node === document.activeElement));
          await byKeyboard(page, graph.getByRole("button", { name: "Previous stage" }));
          await byKeyboard(page, graph.getByRole("button", { name: "Next stage" }));
          await byKeyboard(page, slider, "End");
          assert.equal(await nodes.last().getAttribute("aria-current"), "step");
          assert.equal(await slider.getAttribute("aria-valuetext"), await nodes.last().locator("strong").textContent());
          if (section === "incidents") assert.equal(await nodes.last().getAttribute("data-outcome"), "block");
          await byKeyboard(page, graph.getByRole("button", { name: "Trace a finding" }));
          const aria = await graph.ariaSnapshot();
          assert.match(aria, /Stages in order:/);
          assert.match(aria, /Scrub stages/);
          assert.match(aria, /status: "?Stage/);
          keyboardSnapshot += aria + "\n";
          const diff = graph.getByRole("region", { name: /sample fix diff$/i });
          await diff.waitFor();
          assert.ok(await diff.evaluate((node) => node.scrollWidth <= node.clientWidth + 1));
          await graph.screenshot({ path: join(destination, `flow-${file}.png`), animations: "disabled" });
          await byKeyboard(page, slider, "Home");
        }
        await writeFile(join(destination, "flows.aria.yml"), keyboardSnapshot);

        const diff = incident.getByRole("region", { name: /sample fix diff$/i });
        await byKeyboard(page, incident.locator(".pg-flow-evidence > :last-child").getByRole("button", { name: "Copy code" }));
        await incident.getByText("Copied", { exact: true }).waitFor();
        assert.match(await page.evaluate(() => navigator.clipboard.readText()), /checkout@[0-9a-f]{40}/);
        await incident.getByRole("slider", { name: "Scrub stages" }).press("Home");
        await page.mouse.move(0, 0);
        await incidentMap.scrollIntoViewIfNeeded();
        await byKeyboard(page, incident.getByRole("button", { name: "Play", exact: true }));
        await incidentMap.locator("xpath=self::*[@data-playing='true']").waitFor();
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        await incidentMap.locator("xpath=self::*[@data-playing='false']").waitFor();
        await incidentMap.scrollIntoViewIfNeeded();
        await incidentMap.locator("xpath=self::*[@data-playing='true']").waitFor();
        await page.evaluate(() => {
          Object.defineProperty(document, "hidden", { value: true, configurable: true });
          document.dispatchEvent(new Event("visibilitychange"));
        });
        await incidentMap.locator("xpath=self::*[@data-playing='false']").waitFor();
        await page.evaluate(() => { delete document.hidden; document.dispatchEvent(new Event("visibilitychange")); });
        await byKeyboard(page, page.getByRole("button", { name: "Pause animations", exact: true }));
        await incidentMap.locator("xpath=self::*[@data-playing='false']").waitFor();
        assert.equal(await running(page), 0);
        for (const width of [390, 1440]) {
          await page.setViewportSize({ width, height: 900 });
          assert.ok(await diff.evaluate((node) => node.scrollWidth <= node.clientWidth + 1), `Diff width ${width}px`);
        }
        metrics = { cls: await page.evaluate(() => window.pgPerf.cls),
          tasksDuringPlayback: activeTasks, longestTask: Math.max(0, ...activeTasks) };
        assert.ok(metrics.cls < .05, `CLS ${metrics.cls}`);
        assert.ok(metrics.longestTask <= 100, `Longest task at 4x CPU slowdown: ${metrics.longestTask} ms`);
        await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
        await new Promise((resolve) => setTimeout(resolve, 500));
        await cdp.send("Performance.enable");
        const taskDuration = async () => (await cdp.send("Performance.getMetrics")).metrics.find((metric) => metric.name === "TaskDuration").value;
        const before = await taskDuration();
        await new Promise((resolve) => setTimeout(resolve, 1200));
        metrics.idleTaskMs = (await taskDuration() - before) * 1000;
        assert.ok(metrics.idleTaskMs < 30, `Idle CPU ${metrics.idleTaskMs} ms in 1.2 s`);
        await page.emulateMedia({ reducedMotion: "reduce" });
        await byKeyboard(page, page.getByRole("button", { name: "Resume animations", exact: true }));
        assert.equal(await running(page), 0);
        await checkAxe(page);
        await page.setViewportSize({ width: 390, height: 650 });
        await page.goto(base + "/?mobile=1");
        await byKeyboard(page, page.getByRole("button", { name: "Load workflow examples", exact: true }));
        await page.waitForFunction(() => document.activeElement === document.querySelector("#incidents h2"));
        for (const graph of await page.locator(".pg-flow").all()) {
          const grid = graph.locator(".pg-flow-nodes");
          assert.equal(await grid.evaluate((node) => getComputedStyle(node).gridTemplateColumns.split(" ").length), 1);
        }
        await incident.screenshot({ path: join(destination, "flow-mobile.png"), animations: "disabled" });
        await page.getByRole("contentinfo").scrollIntoViewIfNeeded();
        const mobileNav = page.getByRole("button", { name: "Open navigation", exact: true });
        await byKeyboard(page, mobileNav);
        await page.getByRole("dialog", { name: "Navigation" }).waitFor();
        await page.keyboard.press("Escape");
        await page.getByRole("dialog", { name: "Navigation" }).waitFor({ state: "hidden" });
        assert.ok(await mobileNav.evaluate((node) => node === document.activeElement));
      } else {
        await page.route("https://api.github.com/repos/motion-fixture/first**", async (route) => {
          const path = new URL(route.request().url()).pathname;
          const data = path.endsWith("/branches") ? [{ name: "main" }] :
            path.endsWith("/workflows") ? [{ type: "file", name: "check.yml" }] : { default_branch: "main", private: false, archived: false };
          await route.fulfill({ json: data });
        });
        await ready(page, "/app/settings");
        await page.getByLabel("Username", { exact: true }).fill("motion-operator");
        await page.getByLabel("Password", { exact: true }).fill("motion-local-fixture");
        const login = page.waitForResponse((response) => response.url().endsWith("/api/auth/login") && response.ok());
        await byKeyboard(page, page.getByRole("button", { name: "Sign in", exact: true }));
        await login;
        await ready(page, "/app");
        await page.getByRole("definition").first().waitFor();
        await writeFile(join(destination, "overview.aria.yml"), await page.getByRole("main").ariaSnapshot());
        await page.screenshot({ path: join(destination, "overview-motion.png"), animations: "disabled" });
        await ready(page, "/app/findings");
        await byKeyboard(page, page.getByRole("button", { name: "Critical", exact: true }));
        const row = page.locator("tbody tr").first();
        await byKeyboard(page, row);
        const drawer = page.getByRole("dialog");
        await drawer.waitFor();
        const drawerAria = await drawer.ariaSnapshot();
        for (const title of ["Evidence", "Rule guidance", "Fix", "History"]) assert.match(drawerAria, new RegExp(title, "i"));
        await writeFile(join(destination, "drawer.aria.yml"), drawerAria);
        await checkAxe(page);
        await page.screenshot({ path: join(destination, "findings-drawer.png"), animations: "disabled" });
        await page.keyboard.press("Escape");
        await page.getByRole("dialog").waitFor({ state: "detached" });
        assert.ok(await row.evaluate((node) => node === document.activeElement && node.matches(":focus-visible")));
        await page.keyboard.press("?");
        await page.getByRole("dialog", { name: "Keyboard shortcuts" }).waitFor();
        await page.keyboard.press("Escape");

        await ready(page, "/app/pipelines");
        await byKeyboard(page, page.getByRole("button", { name: "Connect repository", exact: true }).first());
        const dialog = page.getByRole("dialog", { name: "Connect repository" });
        await dialog.locator("#connect-repo-url").fill("https://github.com/motion-fixture/first");
        await page.keyboard.press("Tab");
        await dialog.locator("#connect-pipeline-id").waitFor();
        await dialog.locator("#connect-pipeline-id").fill("pipe-motion-first");
        const create = page.waitForResponse((response) => response.url().endsWith("/api/pipelines") && response.status() === 201);
        await byKeyboard(page, dialog.getByRole("button", { name: "Connect repository", exact: true }));
        assert.equal((await (await create).json()).last_scan_status, "queued");
        const card = page.getByText("pipe-motion-first", { exact: true }).locator("xpath=ancestor::div[contains(@class,'pg-panel')][1]");
        await card.getByText("Scanning", { exact: true }).waitFor();
        await page.screenshot({ path: join(destination, "pipeline-running.png"), animations: "disabled" });
        await card.getByText("1 file scanned", { exact: true }).waitFor();
        await byKeyboard(page, card.getByRole("link", { name: "View findings" }));
        const scannedFinding = page.locator("tbody tr").filter({ hasText: "PG-WF-019" }).first();
        await byKeyboard(page, scannedFinding);
        const scannedDrawer = page.getByRole("dialog");
        await scannedDrawer.getByRole("region", { name: /\.github\/workflows\/check\.yml/ }).waitFor();
        await scannedDrawer.getByRole("button", { name: "Copy commit SHA" }).waitFor();
        await scannedDrawer.getByRole("region", { name: "Suggested diff" }).waitFor();
        await writeFile(join(destination, "scanned-drawer.aria.yml"), await scannedDrawer.ariaSnapshot());
        await checkAxe(page);
        await page.screenshot({ path: join(destination, "scanned-drawer.png"), animations: "disabled" });
        await page.keyboard.press("Escape");
        await ready(page, "/app");
        const gates = page.getByRole("list", { name: "Gate status across pipelines" });
        const recordedGate = gates.getByRole("listitem").filter({ hasText: "pipe-motion-first" });
        await recordedGate.getByText("PASS", { exact: true }).waitFor();
        await page.screenshot({ path: join(destination, "recorded-pipeline-gate.png"), animations: "disabled" });
        const tail = await page.request.post(base + "/api/pipelines", {
          headers: { "X-PipelineGuard-CSRF": "1", Origin: base },
          data: { pipeline_id: "pipe-motion-tail", name: "Tail fixture", repository: "https://github.com/motion-fixture/tail", branch: "main" },
        });
        assert.equal(tail.status(), 201);
        await ready(page, "/app/pipelines");
        const trailingCard = page.getByText("pipe-motion-tail", { exact: true }).locator("xpath=ancestor::div[contains(@class,'pg-panel')][1]");
        await trailingCard.getByText("1 file scanned", { exact: true }).waitFor();
        await byKeyboard(page, page.getByRole("button", { name: "Scan all pipelines" }));
        await page.getByRole("alert").filter({ hasText: "GitHub API rate limit" }).first().waitFor();
        await page.getByText(/of \d+ processed · Stopped at GitHub rate limit/).waitFor();
        await page.screenshot({ path: join(destination, "scan-all-rate-limit.png"), animations: "disabled" });
        await byKeyboard(page, page.getByRole("button", { name: "Delete pipeline pipe-motion-first" }));
        const deleted = page.waitForResponse((response) =>
          response.request().method() === "DELETE" && response.url().endsWith("/api/pipelines/pipe-motion-first"));
        await byKeyboard(page, page.getByRole("dialog").getByRole("button", { name: "Delete pipeline", exact: true }));
        assert.equal((await deleted).status(), 200);
        await page.getByRole("dialog").waitFor({ state: "detached" });
        await page.getByRole("button", { name: "Delete pipeline pipe-motion-first" }).waitFor({ state: "detached" });
        assert.equal((await page.request.get(base + "/api/events")).status(), 200);
        const events = await (await page.request.get(base + "/api/events")).json();
        assert.ok(!events.some((event) => event.pipeline_id === "pipe-motion-first"));
        await ready(page, "/app/missing-route");
        await page.getByRole("heading", { name: "Page not found", exact: true }).waitFor();
      }
      assert.deepEqual(errors, []);
    } catch (error) {
      failure = error.stack || error.message;
      await page.screenshot({ path: join(destination, name + "-diagnostic.png"), animations: "disabled" }).catch(() => {});
    } finally {
      await context.close();
    }
    const path = join(videos, name + ".webm");
    await video.saveAs(path);
    await video.delete();
    results.push({ name, passed: !failure, failure, metrics, path });
  }
  for (const theme of ["dark", "light"]) {
    const context = await browser.newContext({ colorScheme: theme, reducedMotion: "reduce", viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    try {
      await ready(page, "/app");
      const distribution = page.locator('[aria-label="Open severity distribution"]');
      const labels = await distribution.locator("li").evaluateAll((rows) => rows.map((row) => [
        row.textContent.trim().split(/\s+/).at(-1), row.querySelector("svg")?.innerHTML,
      ]));
      assert.equal(labels.length, 4);
      assert.ok(labels.every((label) => label[1]));
      assert.equal(new Set(labels.map(([label]) => label)).size, 4);
      assert.equal(new Set(labels.map(([, glyph]) => glyph)).size, 4);
      const cdp = await context.newCDPSession(page);
      for (const type of ["protanopia", "deuteranopia", "tritanopia", "achromatopsia"]) {
        await cdp.send("Emulation.setEmulatedVisionDeficiency", { type });
        await page.screenshot({ path: join(destination, `vision-${theme}-${type}.png`), animations: "disabled" });
      }
      results.push({ name: `Severity shapes and labels under emulated vision deficiency (${theme})`, passed: true });
    } catch (error) {
      results.push({ name: `Severity shapes and labels under emulated vision deficiency (${theme})`, passed: false, failure: error.message });
    } finally {
      await context.close();
    }
  }
  return results;
}

function running(page) {
  return page.evaluate(() => document.getAnimations().filter(({ playState }) => playState === "running").length);
}
