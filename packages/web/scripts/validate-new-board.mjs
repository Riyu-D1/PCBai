#!/usr/bin/env node
// Validate the guided New board flow against a real local API.

import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const webUrl = process.env.PCBAI_WEB_URL || "http://127.0.0.1:5173";
const token = process.env.PCBAI_API_TOKEN || "screenshot-token";
const outDir = process.env.PCBAI_SCREENSHOT_DIR || "/tmp/pcbai-screenshots";

await mkdir(outDir, { recursive: true });
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
await page.goto(`${webUrl}/projects`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.getByRole("heading", { name: "New board" }).waitFor({ timeout: 10000 });
await page.getByText("esp32s3 usbc breakout", { exact: false }).first().waitFor({ timeout: 10000 });
await page.getByText("relay io board", { exact: false }).first().waitFor({ timeout: 10000 });

await page.getByPlaceholder(/RP2040 USB-C breakout/).fill("RP2040 USB-C breakout with GPIO headers");
await page.getByRole("button", { name: "Show agent prompt" }).click();
await page.getByText("Prompt to paste into your coding agent").waitFor({ timeout: 10000 });
if ((await page.getByRole("button", { name: "Draft with configured LLM" }).count()) !== 0) {
  throw new Error("BYO LLM draft button should be hidden when no endpoint is configured");
}

await page.getByText("rp2040 usbc breakout", { exact: false }).first().click();
await page.locator('[data-testid="spec-editor"]').waitFor({ timeout: 5000 });
await page.getByText(/Valid spec: rp2040-usbc-breakout/).waitFor({ timeout: 10000 });

await page.locator('[data-testid="spec-editor"]').fill("spec_version: 1\nboard:\n  name: broken\n");
await page.getByText(/Invalid spec:/).waitFor({ timeout: 10000 });
await page.screenshot({ path: path.join(outDir, "web-new-board.png"), fullPage: true });
await browser.close();
console.log("new board flow passed");
