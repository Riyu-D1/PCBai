#!/usr/bin/env node
// Capture the nine PCBai web screens against a real local API/project.
// Requires: API on PCBAI_API_URL, web dev server on PCBAI_WEB_URL, and
// PCBAI_API_TOKEN. The script opens PCBAI_EXAMPLE_PROJECT through the API.

import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const apiUrl = process.env.PCBAI_API_URL || "http://127.0.0.1:8765";
const webUrl = process.env.PCBAI_WEB_URL || "http://127.0.0.1:5173";
const token = process.env.PCBAI_API_TOKEN || "screenshot-token";
const projectPath = process.env.PCBAI_EXAMPLE_PROJECT || path.join(repo, "examples/esp32s3-usbc-breakout");
const outDir = process.env.PCBAI_SCREENSHOT_DIR || path.join(repo, "docs/screenshots");

const openResponse = await fetch(`${apiUrl}/projects/open?path=${encodeURIComponent(projectPath)}`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}` },
});
if (!openResponse.ok) {
  throw new Error(`failed to open example project through API: HTTP ${openResponse.status} ${await openResponse.text()}`);
}
const opened = await openResponse.json();
const project = opened.data;
const key = project.name || project.id;

await mkdir(outDir, { recursive: true });
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);

const screens = [
  ["01-projects", `${webUrl}/projects`, 1800],
  ["02-overview", `${webUrl}/project/${key}/overview`, 8000],
  ["03-schematic", `${webUrl}/project/${key}/schematic`, 22000],
  ["04-board", `${webUrl}/project/${key}/board`, 22000],
  ["05-3d", `${webUrl}/project/${key}/3d`, 12000],
  ["06-bom-parts", `${webUrl}/project/${key}/bom`, 5000],
  ["07-order-gate", `${webUrl}/project/${key}/gate`, 5000],
  ["08-fab-review", `${webUrl}/project/${key}/fab-review`, 2200],
  ["09-journal", `${webUrl}/project/${key}/journal`, 2200],
];

for (const [name, url, settleMs] of screens) {
  await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("h1", { timeout: 15000 });
  await page.waitForFunction(
    () => !document.body.innerText.includes("Loading…") && !document.body.innerText.includes("Loading viewer…"),
    undefined,
    { timeout: settleMs + 10000 },
  );
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(outDir, `web-${name}.png`), fullPage: true });
  console.log(`captured web-${name}.png`);
}

await browser.close();
