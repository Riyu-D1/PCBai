#!/usr/bin/env node
// Live browser validation for autosave and crash-recovery metadata. It uses a
// disposable copy of fast-test, so no committed example files are mutated.

import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const apiBase = process.env.PCBAI_API ?? "http://127.0.0.1:8765";
const webBase = process.env.PCBAI_WEB ?? "http://127.0.0.1:5190";
const token = process.env.PCBAI_TOKEN ?? "screenshot-token";

async function api(route, options = {}) {
  const response = await fetch(`${apiBase}${route}`, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(options.headers ?? {}) },
  });
  const body = await response.json();
  if (!response.ok || !body.ok) throw new Error(`${route}: ${body.error?.message ?? response.status}`);
  return body.data;
}

async function main() {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-autosave-validation-"));
  const source = path.join(repoRoot, "examples", "fast-test");
  await fs.cp(source, temp, {
    recursive: true,
    filter: (src) => !/(^|[\\/])(\.pcbai|build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite"),
  });
  const opened = await api(`/projects/open?path=${encodeURIComponent(temp)}`, { method: "POST" });
  const key = opened.id;
  const recoveryKey = `pcbai-recovery-v1:${key}`;

  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
  const results = [];
  const check = (name, condition, detail = "") => {
    if (!condition) throw new Error(`${name} failed ${detail}`);
    results.push(`${name}: pass`);
    console.log(`${name}: pass`);
  };
  const storedRecovery = () => page.evaluate((storageKey) => {
    const raw = window.localStorage.getItem(storageKey);
    return raw ? JSON.parse(raw) : null;
  }, recoveryKey);

  async function waitForInputValue(locator, expected, timeout = 10000) {
    const deadline = Date.now() + timeout;
    let actual = "";
    while (Date.now() < deadline) {
      actual = await locator.inputValue().catch(() => "");
      if (actual === String(expected)) return;
      await page.waitForTimeout(100);
    }
    throw new Error(`input value did not become ${expected}; last value ${actual}`);
  }

  async function selectBoardR1() {
    const selector = page.locator('select[aria-label="Footprint"]');
    await selector.waitFor({ timeout: 20000 });
    await selector.selectOption("R1");
    await page.waitForFunction(() => document.querySelector('[data-testid="placement-panel"] h3')?.textContent === "R1", undefined, { timeout: 5000 });
  }

  async function selectSchematicR1() {
    const selector = page.locator('select[aria-label="Component"]');
    await selector.waitFor({ timeout: 20000 });
    await selector.selectOption("R1");
    await page.waitForFunction(() => document.querySelector('[data-testid="component-panel"] h3')?.textContent === "R1", undefined, { timeout: 5000 });
  }

  try {
    await page.goto(`${webBase}/project/${key}/board`, { waitUntil: "domcontentloaded" });
    await selectBoardR1();
    const originalX = Number(await page.getByLabel("X mm").inputValue());
    const dirtyX = Number((originalX + 1.25).toFixed(3));
    await page.getByLabel("X mm").fill(String(dirtyX));
    await page.keyboard.press("Control+S");
    await page.waitForTimeout(150);
    let recovery = await storedRecovery();
    check("Ctrl+S flush stores board draft", recovery?.drafts?.board?.x === dirtyX, JSON.stringify(recovery));
    check("topbar reports saved state", (await page.getByTestId("save-state").textContent()) === "Saved", await page.getByTestId("save-state").textContent());

    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector('[data-testid="save-state"]', { timeout: 10000 });
    check("reload surfaces recovery without overwriting", (await page.getByTestId("save-state").textContent()) === "Recovery available", await page.getByTestId("save-state").textContent());

    await page.goto(`${webBase}/projects`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector('[data-testid="recovery-available"]', { timeout: 30000 });
    await page.getByRole("button", { name: "Inspect" }).first().click();
    const inspected = JSON.parse(await page.locator(".recovery-detail").first().textContent());
    check("home inspect shows real board recovery", inspected?.board?.x === dirtyX && inspected?.board?.ref === "R1", JSON.stringify(inspected));
    await page.getByRole("button", { name: "Restore" }).first().click();
    await page.waitForTimeout(1000);
    check("home restore opens project recovery", !page.url().includes("restoreRecovery") && page.url().includes(`/project/${key}/`), page.url());

    await page.locator(".workspace-tabs").getByRole("link", { name: /PCB/ }).click();
    await waitForInputValue(page.getByLabel("X mm"), dirtyX);
    check("restored board draft populates inspector", Number(await page.getByLabel("X mm").inputValue()) === dirtyX, await page.getByLabel("X mm").inputValue());

    await page.getByLabel("X mm").fill(String(originalX));
    await page.keyboard.press("Control+S");
    await page.waitForTimeout(150);
    recovery = await storedRecovery();
    check("returning board input to source value clears recovery", recovery === null, JSON.stringify(recovery));

    await fs.appendFile(path.join(temp, "fast-test.kicad_pcb"), "\n");
    await page.waitForFunction(() => document.querySelector('[data-testid="save-state"]')?.textContent === "External change", undefined, { timeout: 5000 });
    check("outside KiCad file edit is surfaced", true);

    await page.goto(`${webBase}/project/${key}/schematic`, { waitUntil: "domcontentloaded" });
    await selectSchematicR1();
    const valueInput = page.getByTestId("component-panel").getByLabel("Value");
    const originalValue = await valueInput.inputValue();
    const dirtyValue = `${originalValue}-recovery`;
    await valueInput.fill(dirtyValue);
    await page.keyboard.press("Control+S");
    await page.waitForTimeout(150);
    recovery = await storedRecovery();
    check("Ctrl+S flush stores schematic draft", recovery?.drafts?.schematic?.value === dirtyValue && recovery?.drafts?.schematic?.ref === "R1", JSON.stringify(recovery));

    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector('[data-testid="save-state"]', { timeout: 10000 });
    await page.getByRole("button", { name: "Restore recovery" }).click();
    await waitForInputValue(valueInput, dirtyValue);
    check("restored schematic draft populates inspector", (await valueInput.inputValue()) === dirtyValue, await valueInput.inputValue());

    await valueInput.fill(originalValue);
    await page.keyboard.press("Control+S");
    await page.waitForTimeout(150);
    recovery = await storedRecovery();
    check("returning schematic input to source value clears recovery", recovery === null, JSON.stringify(recovery));

    await valueInput.fill(`${originalValue}-discard`);
    await page.keyboard.press("Control+S");
    await page.waitForTimeout(150);
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector('[data-testid="save-state"]', { timeout: 10000 });
    page.once("dialog", (dialog) => void dialog.accept());
    await page.getByRole("button", { name: "Discard" }).click();
    await page.waitForTimeout(150);
    recovery = await storedRecovery();
    check("discard removes recovery metadata", recovery === null, JSON.stringify(recovery));

    await page.screenshot({ path: path.join(temp, "autosave-validation.png"), fullPage: true });
    console.log(`validation screenshot: ${path.join(temp, "autosave-validation.png")}`);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
