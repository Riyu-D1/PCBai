#!/usr/bin/env node
// Live GUI validation for the human order-gate sign-off control in both states.

import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const apiBase = process.env.PCBAI_API ?? process.env.PCBAI_API_URL ?? "http://127.0.0.1:8765";
const webBase = process.env.PCBAI_WEB ?? process.env.PCBAI_WEB_URL ?? "http://127.0.0.1:5173";
const token = process.env.PCBAI_TOKEN ?? process.env.PCBAI_API_TOKEN ?? "screenshot-token";

async function api(route, options = {}) {
  const response = await fetch(`${apiBase}${route}`, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(options.headers ?? {}) },
  });
  const body = await response.json();
  if (!response.ok || !body.ok) throw new Error(`${route}: ${body.error?.message ?? response.status}`);
  return body.data;
}

async function copyExample(destination) {
  const source = path.join(repoRoot, "examples", "esp32s3-usbc-breakout");
  await fs.cp(source, destination, {
    recursive: true,
    filter: (src) => !/(^|[\\/])(\.pcbai|build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite"),
  });
}

async function main() {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-gate-signoff-validation-"));
  const readyProject = path.join(temp, "ready");
  const blockedProject = path.join(temp, "blocked");
  await copyExample(readyProject);
  await copyExample(blockedProject);

  const readyOpened = await api(`/projects/open?path=${encodeURIComponent(readyProject)}`, { method: "POST" });
  const blockedOpened = await api(`/projects/open?path=${encodeURIComponent(blockedProject)}`, { method: "POST" });
  const readyKey = readyOpened.id;
  const blockedKey = blockedOpened.id;

  const gate = await api(`/projects/${readyKey}/gate/run`, { method: "POST", body: JSON.stringify({ boards: 5 }) });
  if (gate.status !== "ready_for_signoff") throw new Error(`validation project gate is not ready: ${gate.status}`);

  const reportPath = path.join(readyProject, "build", "pcbai", "gate", "gate-report.json");
  const report = JSON.parse(await fs.readFile(reportPath, "utf8"));
  report.status = "blocked";
  report.artifacts = {};
  report.blocking = [{
    id: "validation-blocked-finding",
    severity: "error",
    rule: "validation_blocked_state",
    message: "validation-only blocked finding; not a hardware or supplier fact",
    location: { ref: null, net: null, x: null, y: null, layer: null },
    evidence: [],
    confidence: "high",
    fix_hint: "This row exists only to exercise the disabled sign-off state.",
    source: "pcbai",
  }];
  const blockedReportPath = path.join(blockedProject, "build", "pcbai", "gate", "gate-report.json");
  await fs.mkdir(path.dirname(blockedReportPath), { recursive: true });
  await fs.writeFile(blockedReportPath, JSON.stringify(report, null, 2), "utf8");

  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const check = (name, condition, detail = "") => {
    if (!condition) throw new Error(`${name} failed ${detail}`);
    console.log(`${name}: pass`);
  };

  try {
    await page.goto(`${webBase}/project/${readyKey}/gate`, { waitUntil: "domcontentloaded" });
    await page.getByTestId("signoff-button").waitFor({ timeout: 20000 });
    await page.getByLabel("Human signer name").fill("Validation Human");
    await page.waitForFunction(() => !document.querySelector('[data-testid="signoff-button"]')?.disabled, undefined, { timeout: 10000 });
    check("sign-off enabled for a ready gate after human name", true);
    await page.getByTestId("signoff-button").click();
    await page.getByText("Signed off by Validation Human.", { exact: false }).waitFor({ timeout: 10000 });
    check("enabled sign-off posts through the API", true);

    await page.goto(`${webBase}/project/${blockedKey}/gate`, { waitUntil: "domcontentloaded" });
    await page.getByTestId("signoff-button").waitFor({ timeout: 20000 });
    await page.getByLabel("Human signer name").fill("Validation Human");
    await page.waitForFunction(() => document.querySelector('[data-testid="signoff-button"]')?.disabled === true, undefined, { timeout: 10000 });
    await page.getByText("Sign-off disabled: the gate is blocked.").waitFor({ timeout: 5000 });
    check("sign-off disabled for a blocked gate", true);
    check("gate validation had no browser errors", pageErrors.length === 0, pageErrors.join("; "));
    console.log("gate signoff validation passed");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
