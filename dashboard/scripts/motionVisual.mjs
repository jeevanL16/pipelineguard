import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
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
        const scene = page.locator("#incidents figure");
        const stage = scene.getByRole("list");
        await scene.scrollIntoViewIfNeeded();
        const packet = scene.locator("circle");
        const start = await packet.getAttribute("style");
        await byKeyboard(page, scene.getByRole("button", { name: "Play", exact: true }));
        await stage.locator("xpath=self::*[@data-playing='true']").waitFor();
        await page.evaluate(() => { window.pgPerf.tasks.length = 0; });
        await page.waitForFunction((initial) =>
          document.querySelector("#incidents .pg-flow-rail circle").getAttribute("style") !== initial, start);
        await page.waitForFunction(() =>
          !document.querySelector("#incidents .pg-flow-rail circle").getAnimations().some((animation) => animation.playState === "running"));
        const activeTasks = await page.evaluate(() => [...window.pgPerf.tasks]);
        await byKeyboard(page, scene.getByRole("button", { name: "Pause", exact: true }));
        await byKeyboard(page, scene.getByRole("button", { name: "Previous stage" }));
        await byKeyboard(page, scene.getByRole("button", { name: "Next stage" }));
        await byKeyboard(page, page.getByRole("button", { name: "With guard", exact: true }));
        await scene.getByText("Runner protected").waitFor();
        await scene.getByText("BLOCK · PG-WF-019").waitFor();
        await byKeyboard(page, scene.getByRole("button", { name: "Play", exact: true }));
        await scene.getByText("Stage 2 of 4", { exact: true }).waitFor();
        await stage.locator("xpath=self::*[@data-playing='false']").waitFor();
        await byKeyboard(page, page.getByRole("button", { name: "Without guard", exact: true }));
        await scene.getByText("Runner impact").waitFor();
        const tabs = page.locator("#incidents").getByRole("tab");
        await byKeyboard(page, tabs.first(), "ArrowRight");
        await page.locator("#incidents").getByRole("tab", { name: "Secret written to logs", selected: true }).waitFor();
        await byKeyboard(page, page.locator("#incidents").getByRole("button", { name: "Copy code" }));
        await page.locator("#incidents").getByText("Copied", { exact: true }).waitFor();
        assert.ok(await page.evaluate(async () => (await navigator.clipboard.readText()).includes("secrets.NPM_TOKEN")));
        await page.screenshot({ path: join(destination, "landing-flow.png"), animations: "disabled" });
        await byKeyboard(page, scene.getByRole("button", { name: "Play", exact: true }));
        await stage.locator("xpath=self::*[@data-playing='true']").waitFor();
        await page.evaluate(() => window.scrollTo(0, 0));
        await stage.locator("xpath=self::*[@data-playing='false']").waitFor();
        await scene.scrollIntoViewIfNeeded();
        await stage.locator("xpath=self::*[@data-playing='true']").waitFor();
        await page.evaluate(() => {
          Object.defineProperty(document, "hidden", { value: true, configurable: true });
          document.dispatchEvent(new Event("visibilitychange"));
        });
        await stage.locator("xpath=self::*[@data-playing='false']").waitFor();
        await page.evaluate(() => { delete document.hidden; document.dispatchEvent(new Event("visibilitychange")); });
        await byKeyboard(page, page.getByRole("button", { name: "Pause animations", exact: true }));
        await stage.locator("xpath=self::*[@data-playing='false']").waitFor();
        assert.equal(await running(page), 0);
        for (const width of [390, 1440]) {
          await page.setViewportSize({ width, height: 900 });
          const diff = page.locator("#incidents [role=tabpanel]:not([hidden]) [role=region]");
          assert.ok(await diff.evaluate((node) => node.scrollWidth <= node.clientWidth + 1), `Diff width ${width}px`);
        }
        metrics = { cls: await page.evaluate(() => window.pgPerf.cls),
          tasksDuringPlayback: activeTasks, longestTask: Math.max(0, ...activeTasks) };
        assert.ok(metrics.cls < .05, `CLS ${metrics.cls}`);
        assert.ok(metrics.longestTask <= 100, `Longest task at 4× CPU slowdown: ${metrics.longestTask} ms`);
        await cdp.send("Performance.enable");
        const taskDuration = async () => (await cdp.send("Performance.getMetrics")).metrics.find((m) => m.name === "TaskDuration").value;
        const before = await taskDuration();
        await new Promise((resolve) => setTimeout(resolve, 1200));
        metrics.idleTaskMs = (await taskDuration() - before) * 1000;
        assert.ok(metrics.idleTaskMs < 30, `Idle CPU ${metrics.idleTaskMs} ms in 1.2 s`);
        await page.emulateMedia({ reducedMotion: "reduce" });
        await byKeyboard(page, page.getByRole("button", { name: "Resume animations", exact: true }));
        assert.equal(await running(page), 0);
        await page.setViewportSize({ width: 390, height: 650 });
        await page.goto(base + "/?mobile=1");
        await byKeyboard(page, page.getByRole("button", { name: "Load workflow examples", exact: true }));
        await page.waitForFunction(() => document.activeElement === document.querySelector("#playground h2"));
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
        await page.screenshot({ path: join(destination, "overview-motion.png"), animations: "disabled" });
        await ready(page, "/app/findings");
        await byKeyboard(page, page.getByRole("button", { name: "Critical", exact: true }));
        const row = page.locator("tbody tr").first();
        await byKeyboard(page, row);
        await page.getByRole("dialog").waitFor();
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
        await page.getByRole("row").filter({ hasText: ".github/workflows/check.yml" }).first().waitFor();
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
      failure = error.message;
      await page.screenshot({ path: join(destination, name + "-diagnostic.png"), animations: "disabled" }).catch(() => {});
    } finally {
      await context.close();
    }
    const path = join(videos, name + ".webm");
    await video.saveAs(path);
    await video.delete();
    results.push({ name, passed: !failure, failure, metrics, path });
  }
  return results;
}

function running(page) {
  return page.evaluate(() => document.getAnimations().filter(({ playState }) => playState === "running").length);
}
