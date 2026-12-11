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
const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-debug-undo-"));
await fs.cp(path.join(repoRoot, "examples", "fast-test"), temp, { recursive: true, filter: (src) => !/(^|[\\/])(\.pcbai|build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite") });
const opened = await api(`/projects/open?path=${encodeURIComponent(temp)}`, { method: "POST" });
const key = opened.id;
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
page.on("pageerror", (error) => console.error(`pageerror: ${error.message}\n${(error.stack ?? "").split("\n").slice(0, 6).join("\n")}`));
page.on("console", (m) => { if (m.text().includes("[debug-undo]")) console.log("PAGE:", m.text()); });
page.on("response", (res) => { if (res.url().includes("/undo") || res.url().includes("/commands") || res.url().includes("/graph")) console.log(`NET ${res.status()} ${res.url().replace(/.*\/projects/, "/projects")}`); });
await page.addInitScript((value) => {
  window.localStorage.setItem("pcbai-api-token", value);
  window.__fetchLog = [];
  const orig = window.fetch;
  window.fetch = function(...args) {
    const url = String(args[0]?.url ?? args[0]);
    const id = window.__fetchLog.length;
    const entry = { id, url: url.replace(/.*\/projects/, "/projects").slice(0, 80), start: Date.now() % 100000, end: null };
    window.__fetchLog.push(entry);
    return orig.apply(this, args).then((res) => {
      entry.end = Date.now() % 100000;
      entry.status = res.status;
      return res;
    }).catch((err) => {
      entry.end = Date.now() % 100000;
      entry.error = String(err);
      throw err;
    });
  };
}, token);
await page.goto(`${webBase}/project/${key}/board`, { waitUntil: "domcontentloaded" });
const selector = page.locator('select[aria-label="Footprint"]');
await selector.waitFor({ timeout: 20000 });
await selector.selectOption("R1");
await page.waitForTimeout(500);

const waitStatus = async (fragment, timeout = 30000) => {
  await page.waitForFunction((expected) => Array.from(document.querySelectorAll('[role="status"]')).some((el) => el.textContent?.includes(expected)), fragment, { timeout });
};

// cycle 1: nudge + undo
console.log("-- nudge 1");
await page.getByRole("button", { name: "→ 0.1" }).click();
await waitStatus("Re-run DRC");
console.log("-- nudge 1 status visible; clicking undo 1");
await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
await waitStatus("undone");
console.log("-- undo 1 status visible");

// cycle 2: type rotation 45, nudge, undo
await page.getByLabel("Rotation°").fill("45");
console.log("-- nudge 2 (after typing 45)");
await page.getByRole("button", { name: "→ 0.1" }).click();
await waitStatus("Re-run DRC");
console.log("-- nudge 2 status visible; clicking undo 2");
await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
for (let i = 0; i < 8; i += 1) {
  await page.waitForTimeout(1000);
  const state = await page.evaluate(() => ({
    regions: Array.from(document.querySelectorAll('[role="status"],[role="alert"]')).map((x) => x.textContent),
    buttons: document.querySelectorAll(".side-panel button").length,
    undoEnabled: !Array.from(document.querySelectorAll(".side-panel button")).find((b) => b.textContent === "Undo")?.disabled,
    blank: !document.querySelector(".side-panel"),
  }));
  console.log(`t${i + 1}`, JSON.stringify(state));
  if (state.regions.some((r) => r?.includes("undone"))) { console.log("UNDO 2 STATUS APPEARED"); break; }
}
const log = await page.evaluate(() => window.__fetchLog);
console.log("FETCH LOG (last 40):");
for (const e of log.slice(-40)) console.log(`  #${e.id} ${e.url} start=${e.start} end=${e.end ?? "PENDING"} status=${e.status ?? e.error ?? "-"}`);
const events = log.filter((e) => e.url.includes("/events"));
console.log(`events streams: total=${events.length} pending=${events.filter((e) => e.end === null).length}`);
const pend = log.filter((e) => e.end === null && !e.url.includes("/events"));
console.log(`pending non-events fetches: ${pend.length}`, pend.map((e) => `#${e.id} ${e.url}`));

await browser.close();
