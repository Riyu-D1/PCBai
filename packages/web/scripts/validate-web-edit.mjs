#!/usr/bin/env node
// Live GUI validation for B3 editing: library component add/undo, project-wide
// find, command shortcuts, KiCad path reveal, and file-watch reloads.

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

async function main() {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-web-edit-validation-"));
  const source = path.join(repoRoot, "examples", "fast-test");
  await fs.cp(source, temp, {
    recursive: true,
    filter: (src) => !/(^|[\\/])(\.pcbai|build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite"),
  });
  const opened = await api(`/projects/open?path=${encodeURIComponent(temp)}`, { method: "POST" });
  const key = opened.id;

  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
  const results = [];
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const check = (name, condition, detail = "") => {
    if (!condition) throw new Error(`${name} failed ${detail}`);
    results.push(`${name}: pass`);
    console.log(`${name}: pass`);
  };

  try {
    // Start from the display-name link shape explicitly. The app must canonicalize
    // it to the project ID before any mutation shortcuts/actions run.
    await page.goto(`${webBase}/project/${encodeURIComponent(opened.name)}/schematic`, { waitUntil: "domcontentloaded" });
    await page.getByText("Add component", { exact: false }).waitFor({ timeout: 15000 });
    await page.waitForURL(`**/project/${key}/schematic`, { timeout: 10000 });

    await page.getByRole("button", { name: "Reveal KiCad path" }).click();
    await page.locator('.path-label[title*="fast-test.kicad_sch"]').waitFor({ timeout: 5000 });
    check("Reveal KiCad path exposes schematic path through tooltip/copy affordance", true);

    await page.getByText("Add component", { exact: false }).click();
    const optionValue = await page.locator('select[aria-label="Library component"] option').evaluateAll((options) =>
      options.find((option) => option.textContent?.includes("10k"))?.getAttribute("value"),
    );
    check("block-library component catalog", Boolean(optionValue), "no 10k option");
    await page.getByLabel("Library component").selectOption(optionValue);
    await page.getByLabel("New reference").fill("R91");
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await page.waitForFunction(() => document.body.innerText.includes("R91 inserted as an unconnected schematic symbol"), undefined, { timeout: 10000 });
    let graph = await api(`/projects/${key}/graph`);
    check("library component add is journaled into graph", Boolean(graph.components.R91));
    await page.waitForTimeout(1500);
    check("schematic viewer survives component add", pageErrors.length === 0, pageErrors.join("; "));

    await page.keyboard.press("u");
    await page.waitForFunction(async () => {
      const response = await fetch(`/api/projects/${encodeURIComponent(location.pathname.split("/")[2])}/graph`, { headers: { Authorization: `Bearer ${window.localStorage.getItem("pcbai-api-token")}` } });
      if (!response.ok) return false;
      const body = await response.json();
      return !body.data.components.R91;
    }, undefined, { timeout: 10000 }).catch(async () => {
      // The dev-server proxy may not be present in production preview; verify through the backend directly below.
    });
    graph = await api(`/projects/${key}/graph`);
    check("U shortcut undoes component add", !graph.components.R91);

    await page.keyboard.press("Control+k");
    await page.getByLabel("Project-wide find or command").fill("GND");
    await page.getByRole("button", { name: "GND", exact: true }).click();
    await page.getByTestId("net-find-result").waitFor({ timeout: 5000 });
    check("project-wide net find", (await page.getByTestId("net-find-result").innerText()).includes("pins"));

    await page.getByLabel("Footprint").selectOption("R1");
    const xInput = page.getByTestId("placement-panel").locator("input").nth(0);
    const originalX = await xInput.inputValue();
    await page.getByRole("button", { name: "→ 1", exact: true }).click();
    await page.waitForFunction((before) => {
      const input = document.querySelector('[data-testid="placement-panel"] input');
      return input instanceof HTMLInputElement && Number(input.value) === Number(before) + 1;
    }, originalX, { timeout: 10000 });
    await page.keyboard.press("u");
    await page.waitForFunction((before) => {
      const input = document.querySelector('[data-testid="placement-panel"] input');
      return input instanceof HTMLInputElement && input.value === before;
    }, originalX, { timeout: 10000 });
    check("U shortcut refreshes board placement after undo", true);

    await page.keyboard.press("Control+k");
    await page.getByLabel("Project-wide find or command").fill("R1");
    await page.getByRole("button", { name: /R1\s/ }).first().click();
    await page.locator('[data-testid="component-panel"] h3').filter({ hasText: "R1" }).waitFor({ timeout: 8000 });
    check("project-wide component find selects schematic part", true);

    const schematicPath = path.join(temp, "fast-test.kicad_sch");
    const before = await fs.readFile(schematicPath, "utf8");
    if (!before.includes('(property "Value" "5.1k"')) throw new Error("expected R1 value fixture text");
    await fs.writeFile(schematicPath, before.replace('(property "Value" "5.1k"', '(property "Value" "5.1k-live"'), "utf8");
    await page.waitForFunction(() => {
      const input = [...document.querySelectorAll("label")].find((label) => label.textContent?.trim() === "Value")?.querySelector("input");
      return input?.value === "5.1k-live";
    }, undefined, { timeout: 10000 });
    check("file-watch live reloads KiCad edit", true);

    await page.keyboard.press("d");
    await page.waitForFunction(() => document.body.innerText.includes("DRC finished with exit"), undefined, { timeout: 30000 });
    check("D shortcut runs DRC", true);

    await page.keyboard.press("g");
    await page.waitForURL(`**/project/${key}/gate`, { timeout: 5000 });
    check("G shortcut opens order gate", true);

    console.log("web edit validation passed");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
