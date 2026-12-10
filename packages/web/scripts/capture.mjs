#!/usr/bin/env node
// Capture product UI evidence against a real local API/project.
// Requires API on PCBAI_API_URL and web dev server on PCBAI_WEB_URL.

import { chromium } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { cp, mkdir, mkdtemp, readdir, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import os from "node:os";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const apiUrl = process.env.PCBAI_API_URL || "http://127.0.0.1:8765";
const webUrl = process.env.PCBAI_WEB_URL || "http://127.0.0.1:5173";
const token = process.env.PCBAI_API_TOKEN || "screenshot-token";
const sourceProjectPath = process.env.PCBAI_EXAMPLE_PROJECT || path.join(repo, "examples/esp32s3-usbc-breakout");
const outDir = process.env.PCBAI_SCREENSHOT_DIR || path.join(repo, "docs/screenshots");

async function prepareOwnedCaptureFolder(folder, markerText) {
  const markerPath = path.join(path.dirname(folder), `.${path.basename(folder)}.pcbai-capture-owned`);
  if (existsSync(folder) && (!existsSync(markerPath) || readFileSync(markerPath, "utf8") !== markerText)) {
    throw new Error(`refusing to replace unowned capture folder: ${folder}`);
  }
  await rm(folder, { recursive: true, force: true });
  await mkdir(folder, { recursive: true });
  await writeFile(markerPath, markerText, "utf8");
}

// Product evidence must be reproducible. Capture a pristine copy instead of the
// mutable working example so ignored journals, sign-off files, and local git
// state cannot leak into screenshots or make the diff job depend on a machine.
const captureProjectRoot = path.join(os.tmpdir(), "pcbai-capture-example");
await prepareOwnedCaptureFolder(captureProjectRoot, "temporary PCBai screenshot project copy\n");
const projectPath = path.join(captureProjectRoot, path.basename(sourceProjectPath));
await cp(sourceProjectPath, projectPath, {
  recursive: true,
  filter: (src) => !/(^|[\/])(\.pcbai|build|order)([\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite"),
});

const openResponse = await fetch(`${apiUrl}/projects/open?path=${encodeURIComponent(projectPath)}`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}` },
});
if (!openResponse.ok) {
  throw new Error(`failed to open example project through API: HTTP ${openResponse.status} ${await openResponse.text()}`);
}
const opened = await openResponse.json();
const project = opened.data;
const key = project.id;
const gateResponse = await fetch(`${apiUrl}/projects/${encodeURIComponent(key)}/gate/run`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ boards: 5 }),
});
const gateBody = await gateResponse.json();
if (!gateResponse.ok || !gateBody.ok) {
  throw new Error(`failed to run the example order gate: HTTP ${gateResponse.status} ${JSON.stringify(gateBody)}`);
}
if (gateBody.data.status !== "ready_for_signoff") {
  throw new Error(`example order gate is not ready for signoff: ${gateBody.data.status}`);
}

await mkdir(outDir, { recursive: true });
const browser = await chromium.launch({ headless: true });

const screens = [
  ["01-projects", `${webUrl}/projects`, 2500],
  ["02-overview", `${webUrl}/project/${key}/overview`, 8000],
  ["03-schematic", `${webUrl}/project/${key}/schematic`, 22000],
  ["04-board", `${webUrl}/project/${key}/board`, 22000],
  ["05-3d", `${webUrl}/project/${key}/3d`, 12000],
  ["06-parts", `${webUrl}/project/${key}/bom`, 5000],
  ["07-gate", `${webUrl}/project/${key}/gate`, 5000],
  ["08-agents", `${webUrl}/project/${key}/agents`, 3000],
  ["09-journal", `${webUrl}/project/${key}/journal`, 2500],
  ["10-settings", `${webUrl}/project/${key}/settings`, 3000],
  ["11-fab-review", `${webUrl}/project/${key}/fab-review`, 2500],
];

const captureStills = process.env.PCBAI_CAPTURE_STILLS !== "0";

if (captureStills) for (const theme of ["light", "dark"]) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await page.addInitScript(({ apiToken, mode }) => {
    window.localStorage.setItem("pcbai-api-token", apiToken);
    window.localStorage.setItem("pcbai-theme", mode);
  }, { apiToken: token, mode: theme });
  for (const [name, url, settleMs] of screens) {
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector("h1, .rail-brand", { timeout: 15000 });
    await page.waitForFunction(
      () => !document.body.innerText.includes("Loading…") && !document.body.innerText.includes("Loading viewer…") && !document.body.innerText.includes("Loading project data") && !document.body.innerText.includes("Loading 3D model…") && !document.body.innerText.includes("checking gate…") && !document.body.innerText.includes("KiCad …"),
      undefined,
      { timeout: settleMs + 10000 },
    );
    await page.waitForTimeout(900);
    await page.screenshot({ path: path.join(outDir, `web-${theme}-${name}.png`), fullPage: false });
    console.log(`captured web-${theme}-${name}.png`);
  }
  await context.close();
}

// Record a real guided flow: New board → review a starter → generate → board → gate.
// The video is intentionally at least ten seconds; generation itself may take longer.
const videoRoot = await mkdtemp(path.join(os.tmpdir(), "pcbai-capture-videos-"));
const flowContext = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  recordVideo: { dir: videoRoot, size: { width: 1440, height: 900 } },
});
const flow = await flowContext.newPage();
await flow.addInitScript((value) => {
  window.localStorage.setItem("pcbai-api-token", value);
  window.localStorage.setItem("pcbai-theme", "dark");
}, token);
await flow.goto(`${webUrl}/projects`, { waitUntil: "domcontentloaded", timeout: 30000 });
await flow.getByRole("heading", { name: "New board" }).waitFor({ timeout: 10000 });
await flow.getByPlaceholder(/RP2040 USB-C breakout/).fill("RP2040 USB-C breakout with GPIO headers, reset and boot buttons");
await flow.getByRole("button", { name: "Show agent prompt" }).click();
await flow.getByText("Prompt to paste into your coding agent").waitFor({ timeout: 10000 });
await flow.getByText("rp2040 usbc breakout", { exact: false }).first().click();
await flow.getByText(/Valid spec:/).waitFor({ timeout: 10000 });
const defaultFlowPath = path.join(os.tmpdir(), "pcbai-capture-flow-board");
if (!process.env.PCBAI_CAPTURE_FLOW_PATH) {
  await prepareOwnedCaptureFolder(defaultFlowPath, "temporary PCBai screenshot flow project\n");
}
const flowPath = process.env.PCBAI_CAPTURE_FLOW_PATH || defaultFlowPath;
try {
  if ((await readdir(flowPath)).length > 0) {
    throw new Error(`capture flow path is not empty: ${flowPath}; choose a new or empty folder with PCBAI_CAPTURE_FLOW_PATH`);
  }
} catch (error) {
  if (error?.code !== "ENOENT") throw error;
}
await flow.getByLabel("Project folder", { exact: true }).fill(flowPath);
await flow.getByRole("button", { name: "Generate project" }).click();
await flow.getByText("Created rp2040-usbc-breakout", { exact: false }).waitFor({ timeout: 120000 });
const projectsResponse = await fetch(`${apiUrl}/projects`, { headers: { Authorization: `Bearer ${token}` } });
const projectsBody = await projectsResponse.json();
if (!projectsResponse.ok || !projectsBody.ok) {
  throw new Error(`failed to list registered projects after generation: HTTP ${projectsResponse.status}`);
}
const flowProject = projectsBody.data.find((candidate) => path.resolve(candidate.path) === path.resolve(flowPath));
if (!flowProject) {
  throw new Error(`generated flow project is not registered at ${flowPath}`);
}
const flowKey = encodeURIComponent(flowProject.id);
await flow.goto(`${webUrl}/project/${flowKey}/board`, { waitUntil: "domcontentloaded", timeout: 30000 });
await flow.locator('[data-testid="board-viewer"]').waitFor({ state: "visible", timeout: 45000 });
await flow.waitForTimeout(700);
await flow.waitForFunction(() => !document.body.innerText.includes("Loading project data") && !document.body.innerText.includes("checking gate…"), undefined, { timeout: 30000 });
await flow.waitForTimeout(1200);
await flow.goto(`${webUrl}/project/${flowKey}/gate`, { waitUntil: "domcontentloaded", timeout: 30000 });
await flow.waitForTimeout(700);
await flow.waitForFunction(() => !document.body.innerText.includes("Loading project data") && !document.body.innerText.includes("checking gate…") && (document.body.innerText.includes("Order gate has not been run") || document.body.innerText.includes("ERC:")), undefined, { timeout: 30000 });
await flow.waitForTimeout(1200);
await flowContext.close();
const { copyFile } = await import("node:fs/promises");
const videos = (await readdir(videoRoot)).filter((name) => name.endsWith(".webm"));
if (videos[0]) {
  await copyFile(path.join(videoRoot, videos[0]), path.join(outDir, "new-board-flow.webm"));
  console.log("captured new-board-flow.webm");
}

await browser.close();
