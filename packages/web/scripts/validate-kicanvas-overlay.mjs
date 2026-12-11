#!/usr/bin/env node
// Regression validation for the KiCanvas WebGL overlay highlight. The original
// fixed-function blend inverted the destination color; this checks the dominant
// copper color before/after selecting R1 in real browser-rendered screenshots.

import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, firefox, webkit } from "@playwright/test";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const apiBase = process.env.PCBAI_API ?? "http://127.0.0.1:8765";
const webBase = process.env.PCBAI_WEB ?? "http://127.0.0.1:5173";
const token = process.env.PCBAI_TOKEN ?? "screenshot-token";
const projectPath = process.env.PCBAI_OVERLAY_PROJECT ?? path.join(repoRoot, "examples", "fast-test");

const chromiumMatrix = [
  { label: "chromium-default", type: chromium, args: [] },
  { label: "chromium-disable-gpu", type: chromium, args: ["--disable-gpu"] },
  { label: "chromium-swiftshader", type: chromium, args: ["--use-angle=swiftshader"] },
];
const crossBrowserMatrix = [
  ...chromiumMatrix,
  { label: "firefox-default", type: firefox, args: [] },
  { label: "webkit-default", type: webkit, args: [] },
];
const matrix = process.argv.includes("--all") ? crossBrowserMatrix : chromiumMatrix;

async function api(route, options = {}) {
  const response = await fetch(`${apiBase}${route}`, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(options.headers ?? {}) },
  });
  const body = await response.json();
  if (!response.ok || !body.ok) throw new Error(`${route}: ${body.error?.message ?? response.status}`);
  return body.data;
}

async function screenshotColors(base64) {
  return await new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(image, 0, 0);
      const data = context.getImageData(0, 0, canvas.width, canvas.height).data;
      const counts = new Map();
      for (let index = 0; index < data.length; index += 4) {
        const key = `${data[index]},${data[index + 1]},${data[index + 2]}`;
        counts.set(key, (counts.get(key) ?? 0) + 1);
      }
      resolve([...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8));
    };
    image.onerror = () => reject(new Error("could not decode screenshot"));
    image.src = `data:image/png;base64,${base64}`;
  });
}

function parseColor(text) {
  return text.split(",").map((part) => Number(part));
}

function colorDistance(a, b) {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

async function validateInBrowser({ label, type, args }, projectId) {
  const browser = await type.launch({ headless: true, args });
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
    await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
    await page.goto(`${webBase}/project/${projectId}/board`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(
      () => document.querySelector("kicanvas-embed")?.shadowRoot?.querySelector("kc-board-app")?.viewer?.document,
      undefined,
      { timeout: 15000 },
    );
    await page.waitForTimeout(800);

    const geometry = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      const footprint = viewer.board.find_footprint("R1");
      const rect = viewer.canvas.getBoundingClientRect();
      const start = viewer.viewport.camera.world_to_screen(footprint.bbox.start.copy());
      const end = viewer.viewport.camera.world_to_screen(footprint.bbox.end.copy());
      const x = rect.left + Math.min(start.x, end.x);
      const y = rect.top + Math.min(start.y, end.y);
      const width = Math.abs(start.x - end.x);
      const height = Math.abs(start.y - end.y);
      return { x, y, width, height, centerX: x + width / 2, centerY: y + height / 2 };
    });
    const clip = {
      x: Math.max(0, geometry.x - 10),
      y: Math.max(0, geometry.y - 10),
      width: geometry.width + 20,
      height: geometry.height + 20,
    };

    const before = await page.evaluate(screenshotColors, (await page.screenshot({ clip })).toString("base64"));
    await page.mouse.click(geometry.centerX, geometry.centerY);
    await page.waitForTimeout(600);
    const after = await page.evaluate(screenshotColors, (await page.screenshot({ clip })).toString("base64"));

    const beforeColor = parseColor(before[0][0]);
    const afterColor = parseColor(after[0][0]);
    const inverse = beforeColor.map((channel) => 255 - channel);
    const inversionDistance = colorDistance(afterColor, inverse);
    const visibleChangeDistance = colorDistance(afterColor, beforeColor);
    const result = {
      before: beforeColor,
      after: afterColor,
      inversionDistance: Math.round(inversionDistance * 10) / 10,
      visibleChangeDistance: Math.round(visibleChangeDistance * 10) / 10,
    };
    if (inversionDistance < 100) {
      throw new Error(`${label}: selected copper remains close to inverted color ${JSON.stringify(result)}`);
    }
    if (visibleChangeDistance < 15) {
      throw new Error(`${label}: selection overlay is not visible ${JSON.stringify(result)}`);
    }
    console.log(`${label}: pass ${JSON.stringify(result)}`);
  } finally {
    await browser.close();
  }
}

async function main() {
  const opened = await api(`/projects/open?path=${encodeURIComponent(projectPath)}`, { method: "POST" });
  for (const browserConfig of matrix) {
    await validateInBrowser(browserConfig, opened.id);
  }
  console.log(`kicanvas overlay validation passed (${matrix.length} browser configuration${matrix.length === 1 ? "" : "s"})`);
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
