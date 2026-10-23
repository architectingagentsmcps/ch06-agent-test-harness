import assert from "node:assert/strict";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { chromium } from "playwright";

const root = fileURLToPath(new URL("../../", import.meta.url));
const chapter = JSON.parse(readFileSync(join(root, "chapter.json"), "utf8"));
const base = process.env.BASE_URL ?? `http://127.0.0.1:${chapter.port}`;
const out = join(root, "docs/evidence");
const screenshots = join(root, "screenshots");
mkdirSync(out, {recursive: true});
mkdirSync(screenshots, {recursive: true});
const browser = await chromium.launch({executablePath: process.env.CHROME_PATH || undefined});
const checks = [];
try {
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}, reducedMotion: "reduce"});
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(base);
  await page.getByRole("heading", {name: chapter.title, exact: true}).waitFor();
  await page.screenshot({path: join(screenshots, "overview-desktop.png"), fullPage: true});
  checks.push("chapter-specific overview and goal");
  await page.getByRole("button", {name: "Chapter lab", exact: true}).click();
  if (chapter.number === 2) {
    await page.getByRole("button", {name: "Inspect runtime events"}).click();
    await page.getByRole("heading", {name: "completed: SUPPORTED_PILOT_FACT", exact: true}).waitFor();
    assert.ok(await page.locator(".runtime-events li").count() > 10);
    checks.push("actual runtime events rendered");
    await page.getByLabel("Runtime read allowance", {exact: true}).selectOption("1");
    await page.getByRole("button", {name: "Inspect runtime events"}).click();
    await page.getByRole("heading", {name: "failed: READ_BUDGET_EXHAUSTED", exact: true}).waitFor();
    checks.push("denied-budget event visible without false completion");
  } else if (chapter.number === 3) {
    await page.getByRole("button", {name: "Calculate through MCP"}).click();
    await page.getByRole("heading", {name: "192.0.2.0/26", exact: true}).waitFor();
    checks.push("real MCP calculator result rendered");
    await page.getByLabel("IPv4 address and prefix", {exact: true}).fill("192.0.2.1/33");
    await page.getByRole("button", {name: "Calculate through MCP"}).click();
    await page.getByRole("alert").filter({hasText: "422"}).waitFor();
    checks.push("invalid prefix surfaced explicitly");
    await page.getByLabel("IPv4 address and prefix", {exact: true}).fill("192.0.2.0/31");
    await page.getByRole("button", {name: "Calculate through MCP"}).click();
    await page.getByRole("heading", {name: "192.0.2.0/31", exact: true}).waitFor();
    checks.push("point-to-point assumption and result");
  } else if (chapter.number === 4) {
    await page.getByRole("button", {name: "Create practice session"}).click();
    await page.getByRole("heading", {name: "Practice: active", exact: true}).waitFor();
    let loseFirstAcknowledgement = true;
    await page.route("**/api/sessions/*/actions", async route => {
      if (loseFirstAcknowledgement) {
        loseFirstAcknowledgement = false;
        const response = await route.fetch();
        assert.equal(response.status(), 200);
        await route.abort("failed");
      } else await route.continue();
    });
    await page.getByRole("button", {name: "A logical Layer 2 broadcast domain", exact: true}).click();
    await page.getByRole("heading", {name: "Pending acknowledgement", exact: true}).waitFor();
    await page.getByRole("alert").waitFor();
    await page.screenshot({path: join(screenshots, "lost-acknowledgement-desktop.png"), fullPage: true});
    await page.reload();
    await page.getByRole("button", {name: "Chapter lab", exact: true}).click();
    await page.getByRole("button", {name: "Retry exact pending command"}).click();
    await page.getByText("Revision 1 · 1/3 answered · Score 1", {exact: true}).waitFor();
    checks.push("lost acknowledgement recovered after refresh without duplicate grading");
    await page.getByRole("button", {name: "Pause session", exact: true}).click();
    await page.getByRole("heading", {name: "Practice: paused", exact: true}).waitFor();
    assert.notEqual(await page.locator("fieldset").getAttribute("disabled"), null);
    for (const button of await page.locator("fieldset button").all()) {
      assert.ok(await button.isDisabled());
    }
    await page.getByRole("button", {name: "Resume session", exact: true}).click();
    await page.getByRole("heading", {name: "Practice: active", exact: true}).waitFor();
    checks.push("pause/resume and disabled grading boundary");
  } else if (chapter.number === 5) {
    await page.getByRole("button", {name: "Measure and generate ADR"}).click();
    await page.getByText("observation-driven", {exact: true}).first().waitFor();
    assert.equal(await page.locator("tbody tr").count(), 9);
    checks.push("measured changing-workload ADR and adverse rows");
    await page.getByLabel("Evidence workload", {exact: true}).selectOption("stable");
    await page.getByRole("button", {name: "Measure and generate ADR"}).click();
    await page.getByText("lookup", {exact: true}).first().waitFor();
    assert.equal(await page.locator("tbody tr").count(), 6);
    checks.push("stable workload selects simpler lookup");
  } else {
    await page.getByRole("button", {name: "Run adversarial evaluation", exact: true}).click();
    await page.getByRole("heading", {name: "Learning gate: passed", exact: true}).waitFor({timeout: 60000});
    await page.getByRole("heading", {name: "Production gate: blocked", exact: true}).waitFor();
    assert.equal(await page.locator("tbody tr").count(), 15);
    checks.push("fourteen real/labeled checks and explicitly blocked identity gate");
  }
  await page.screenshot({path: join(screenshots, "chapter-lab-desktop.png"), fullPage: true});
  await page.setViewportSize({width: 390, height: 844});
  await page.screenshot({path: join(screenshots, "chapter-lab-mobile.png"), fullPage: true});
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
  checks.push("390px chapter lab has no document-level horizontal overflow");
  await page.setViewportSize({width: 1440, height: 1000});
  await page.getByRole("button", {name: "Compare policies", exact: true}).click();
  await page.getByRole("button", {name: "Compare all three", exact: true}).click();
  await page.locator(".status.completed").first().waitFor();
  assert.equal(await page.locator(".status.completed").count(), 3);
  checks.push("shared stable-source comparison preserved");
  await page.getByRole("button", {name: "Ingested corpus", exact: true}).click();
  assert.equal(await page.locator("details.source").count(), 7);
  checks.push("all seven ingested original source records visible");
  await page.getByRole("button", {name: "APIs", exact: true}).click();
  await page.locator(".api-list article").first().waitFor();
  assert.equal(await page.locator(".api-list article").count(), chapter.number === 4 ? 13 : 11);
  const swagger = await page.context().newPage();
  await swagger.goto(`${base}/api/docs`);
  await swagger.locator(".swagger-ui .opblock").first().waitFor();
  await swagger.close();
  checks.push("dynamic endpoint inventory and locally served Swagger");
  await page.getByRole("button", {name: "Knowledge Base", exact: true}).click();
  await page.getByRole("button", {name: "Concept Preview", exact: true}).click();
  await page.getByRole("heading", {name: "Concept Preview", exact: true}).waitFor();
  await page.screenshot({path: join(screenshots, "concept-preview-desktop.png"), fullPage: true});
  await page.getByRole("button", {name: "Code Explained", exact: true}).click();
  await page.getByText("chapter_features.py", {exact: true}).waitFor();
  checks.push("chapter-specific concepts and source-code explanation");
  await page.getByRole("button", {name: "Check My Understanding", exact: true}).click();
  for (const [index, question] of chapter.questions.entries()) {
    await page.locator("fieldset").nth(index).getByRole("radio").nth(question.correct).check();
  }
  await page.getByRole("button", {name: "Check my answers", exact: true}).click();
  await page.getByText(/7\s*\/\s*7.*formative practice/).waitFor();
  checks.push("seven chapter-specific questions grade with rationales");
  assert.deepEqual(errors, []);
  writeFileSync(join(out, "browser.json"), JSON.stringify({
    status: "passed", chapter: chapter.number, base_url: base, checks, page_errors: errors,
    scope: "Author-machine browser rehearsal, not independent learner/device proof",
  }, null, 2) + "\n");
  console.log(JSON.stringify({chapter: chapter.number, status: "passed", checks: checks.length}));
} finally { await browser.close(); }
