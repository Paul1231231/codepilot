// Runtime verification for CodePilot. Reads a JSON spec, drives Chromium, and
// prints one JSON result. Usage: node verify.mjs <spec.json>
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const specPath = process.argv[2];
if (!specPath) {
  console.error("usage: node verify.mjs <spec.json>");
  process.exit(2);
}

const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const artifactDir = path.resolve(spec.artifact_dir || ".");
fs.mkdirSync(artifactDir, { recursive: true });
const timeout = Number(spec.timeout_ms || 10000);
const viewport = spec.viewport || { width: 1280, height: 800 };
const consoleErrors = [];
const pageErrors = [];
const requestFailures = [];
const screenshots = [];
const steps = [];

function resolveArtifactPath(relativePath) {
  const target = path.resolve(artifactDir, relativePath);
  const rel = path.relative(artifactDir, target);
  if (rel.startsWith("..") || path.isAbsolute(rel)) {
    throw new Error(`screenshot path escapes artifact_dir: ${relativePath}`);
  }
  return target;
}

function resolveUrl(value) {
  return new URL(value, spec.url).toString();
}

async function waitForText(page, selector, expected, deadline) {
  const locator = page.locator(selector);
  await locator.waitFor({ state: "visible", timeout });
  for (;;) {
    const text = (await locator.textContent()) || "";
    if (text.includes(expected)) return text;
    if (Date.now() > deadline) {
      throw new Error(
        `expected ${JSON.stringify(expected)} inside ${selector}, saw ${JSON.stringify(text.slice(0, 300))}`,
      );
    }
    await page.waitForTimeout(100);
  }
}

async function runStep(page, step) {
  const selector = step.selector;
  const stepTimeout = Number(step.timeout_ms || timeout);
  switch (step.action) {
    case "goto":
      await page.goto(resolveUrl(step.url || spec.url), {
        waitUntil: step.wait_until || "load",
        timeout: stepTimeout,
      });
      return "navigated";
    case "click":
      await page.locator(selector).click({ timeout: stepTimeout });
      return `clicked ${selector}`;
    case "fill":
      await page.locator(selector).fill(String(step.value ?? ""), { timeout: stepTimeout });
      return `filled ${selector}`;
    case "press":
      await page.locator(selector).press(step.key, { timeout: stepTimeout });
      return `pressed ${step.key} on ${selector}`;
    case "select":
      await page.locator(selector).selectOption(String(step.value), { timeout: stepTimeout });
      return `selected ${step.value} on ${selector}`;
    case "check":
      await page.locator(selector).check({ timeout: stepTimeout });
      return `checked ${selector}`;
    case "expect_text": {
      const text = await waitForText(
        page,
        selector || "body",
        String(step.text ?? ""),
        Date.now() + stepTimeout,
      );
      return `saw ${JSON.stringify(String(step.text))} in ${selector || "body"}`;
    }
    case "expect_visible":
      await page.locator(selector).waitFor({ state: "visible", timeout: stepTimeout });
      return `visible ${selector}`;
    case "expect_hidden":
      await page.locator(selector).waitFor({ state: "hidden", timeout: stepTimeout });
      return `hidden ${selector}`;
    case "expect_url": {
      const deadline = Date.now() + stepTimeout;
      for (;;) {
        if (page.url().includes(step.contains || "")) return `url ${page.url()}`;
        if (Date.now() > deadline) {
          throw new Error(`expected url to contain ${step.contains}, saw ${page.url()}`);
        }
        await page.waitForTimeout(100);
      }
    }
    case "wait":
      await page.waitForTimeout(Number(step.ms || 100));
      return `waited ${step.ms}ms`;
    case "screenshot": {
      const target = resolveArtifactPath(step.path || `shot-${screenshots.length + 1}.png`);
      fs.mkdirSync(path.dirname(target), { recursive: true });
      await page.screenshot({ path: target, fullPage: step.full_page !== false });
      screenshots.push(target);
      return `screenshot ${target}`;
    }
    default:
      throw new Error(`unknown action: ${step.action}`);
  }
}

const browser = await chromium.launch({ headless: spec.headless !== false });
const context = await browser.newContext({ viewport });
const page = await context.newPage();
page.on("console", (message) => {
  if (message.type() === "error") consoleErrors.push(message.text());
});
page.on("pageerror", (error) => pageErrors.push(String(error)));
page.on("requestfailed", (request) => {
  requestFailures.push(`${request.method()} ${request.url()} ${request.failure()?.errorText || ""}`);
});

let failure = null;
try {
  for (const [index, step] of (spec.steps || []).entries()) {
    const started = Date.now();
    try {
      const detail = await runStep(page, step);
      steps.push({
        index,
        action: step.action,
        ok: true,
        detail,
        duration_ms: Date.now() - started,
      });
    } catch (error) {
      steps.push({
        index,
        action: step.action,
        ok: false,
        error: String(error && error.message ? error.message : error),
        duration_ms: Date.now() - started,
      });
      throw error;
    }
  }
} catch (error) {
  failure = String(error && error.message ? error.message : error);
  try {
    const target = path.resolve(artifactDir, "failure.png");
    await page.screenshot({ path: target, fullPage: true });
    screenshots.push(target);
  } catch {
    // A screenshot can fail if the page or browser is already gone.
  }
} finally {
  await context.close();
  await browser.close();
}

const failOnConsoleError = Boolean(spec.fail_on_console_error);
const failOnRequestFailure = Boolean(spec.fail_on_request_failure);
const ok =
  failure === null &&
  pageErrors.length === 0 &&
  (!failOnConsoleError || consoleErrors.length === 0) &&
  (!failOnRequestFailure || requestFailures.length === 0);

const result = {
  ok,
  url: spec.url,
  failure,
  steps,
  console_errors: consoleErrors,
  page_errors: pageErrors,
  request_failures: requestFailures,
  screenshots,
};
console.log(JSON.stringify(result, null, 2));
process.exitCode = result.ok ? 0 : 1;