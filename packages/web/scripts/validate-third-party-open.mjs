#!/usr/bin/env node
// Validate the real web "Open project" flow against prepared third-party KiCad projects.
// Requires the API and web dev server to be running and a prepared-projects.json manifest.

import { chromium } from "@playwright/test";
import { readFile, mkdir } from "node:fs/promises";
import path from "node:path";

const apiUrl = process.env.PCBAI_API_URL || "http://127.0.0.1:8765";
const webUrl = process.env.PCBAI_WEB_URL || "http://127.0.0.1:5173";
const token = process.env.PCBAI_API_TOKEN || "screenshot-token";
const manifestPath = process.argv[2] || process.env.PCBAI_PREPARED_PROJECTS;
const outDir = process.env.PCBAI_SCREENSHOT_DIR || "/tmp/pcbai-third-party-web";
if (!manifestPath) throw new Error("pass prepared-projects.json as the first argument or PCBAI_PREPARED_PROJECTS");

const prepared = JSON.parse(await readFile(manifestPath, "utf8"));
if (!Array.isArray(prepared) || prepared.length === 0) throw new Error("prepared-projects.json is empty");

async function api(route, options = {}) {
  const response = await fetch(`${apiUrl}${route}`, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(options.headers ?? {}) },
  });
  const body = await response.json();
  if (!response.ok || !body.ok) throw new Error(`${route}: ${body.error?.message ?? response.status}`);
  return body.data;
}

await mkdir(outDir, { recursive: true });
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
const results = [];

for (const entry of prepared) {
  await page.goto(`${webUrl}/projects`, { waitUntil: "domcontentloaded" });
  await page.getByLabel("Open a KiCad project folder or file").fill(entry.project_file);
  await page.getByRole("button", { name: "Open" }).click();
  await page.waitForFunction(
    () => document.querySelector("#project-path")?.value === "" || document.querySelector('[role="alert"]'),
    undefined,
    { timeout: 30000 },
  );
  if (await page.locator('[role="alert"]').count()) {
    throw new Error(`${entry.id}: web open failed: ${await page.locator('[role="alert"]').first().innerText()}`);
  }

  const listResponse = await api("/projects");
  const opened = listResponse.find((item) => item.path === entry.path || item.path === entry.path.replace(/\/$/, ""));
  if (!opened) throw new Error(`${entry.id}: project did not register after web open`);
  const graph = await api(`/projects/${encodeURIComponent(opened.id)}/graph`);
  const componentCount = Object.keys(graph.components ?? {}).length;
  const placementCount = Object.keys(graph.placements ?? {}).length;
  if (componentCount === 0 || placementCount === 0) {
    throw new Error(`${entry.id}: web-opened project graph is empty (${componentCount}/${placementCount})`);
  }

  await page.getByRole("link", { name: opened.name }).first().click();
  await page.waitForSelector('[data-testid="graph-stats"]', { timeout: 120000 });
  const stats = await page.locator('[data-testid="graph-stats"]').innerText();
  if (!stats.includes(`${componentCount} components`) || !stats.includes(`${placementCount} placements`)) {
    throw new Error(`${entry.id}: overview graph stats mismatch: ${stats}`);
  }
  await page.screenshot({ path: path.join(outDir, `${entry.id}-overview.png`), fullPage: true });
  results.push(`${entry.id}: ${componentCount} components, ${placementCount} placements`);
}

await browser.close();
for (const line of results) console.log(`web-open ok ${line}`);
