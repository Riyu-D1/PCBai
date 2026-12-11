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
  const response = await fetch(`${apiBase}${route}`, { ...options, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(options.headers ?? {}) } });
  const body = await response.json();
  if (!response.ok || !body.ok) throw new Error(`${route}: ${body.error?.message ?? response.status}`);
  return body.data;
}
const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-loadtime-"));
await fs.cp(path.join(repoRoot, "examples", "fast-test"), temp, { recursive: true, filter: (src) => !/(^|[\\/])(\.pcbai|build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite") });
const opened = await api(`/projects/open?path=${encodeURIComponent(temp)}`, { method: "POST" });
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
const t0 = Date.now();
await page.goto(`${webBase}/project/${opened.id}/board`, { waitUntil: "domcontentloaded" });
await page.waitForSelector("kicanvas-embed[data-kicanvas-loaded='true']", { timeout: 30000 }).catch(() => {});
// fallback: poll the attribute on the embed inside host div
let loadedAt = null;
for (let i = 0; i < 60; i += 1) {
  const loaded = await page.evaluate(() => Boolean(document.querySelector("[data-kicanvas-loaded]")));
  if (loaded) { loadedAt = Date.now(); break; }
  await page.waitForTimeout(250);
}
console.log(`board viewer loaded in ${loadedAt ? loadedAt - t0 : "never"}ms`);
// measure main-thread block: sample a rAF counter during a reload
const gaps = await page.evaluate(() => new Promise((resolve) => {
  const samples = [];
  let last = performance.now();
  let count = 0;
  function tick() {
    const now = performance.now();
    samples.push(now - last);
    last = now;
    if (++count < 200) requestAnimationFrame(tick);
    else resolve(samples.sort((a, b) => b - a).slice(0, 10));
  }
  requestAnimationFrame(tick);
}));
console.log("worst rAF gaps over ~3s:", gaps.map((g) => `${g.toFixed(0)}ms`).join(" "));
await browser.close();
