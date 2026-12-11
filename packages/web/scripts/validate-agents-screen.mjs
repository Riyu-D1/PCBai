#!/usr/bin/env node
// Live GUI validation for the read-only Agents coordination screen.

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
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-agents-validation-"));
  const source = path.join(repoRoot, "examples", "fast-test");
  await fs.cp(source, temp, {
    recursive: true,
    filter: (src) => !/(^|[\\/])(build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite"),
  });
  const pcbaiDir = path.join(temp, ".pcbai");
  await fs.mkdir(pcbaiDir, { recursive: true });
  await fs.writeFile(
    path.join(pcbaiDir, "PLAN.md"),
    "# Goal\n\nValidate agent coordination.\n\n# Current state\n\n- fast-test copied fixture\n\n# Task list\n\n- hardware: review the USB-C connector orientation\n\n# Decisions\n\n- none\n\n# Open questions for human\n\n- Is the enclosure height constrained?\n",
    "utf8",
  );
  await fs.writeFile(
    path.join(pcbaiDir, "journal.jsonl"),
    `${JSON.stringify({ applied_at: "2026-12-10T00:00:00Z", command: { id: "1", type: "set_value", actor: "agent:coder", params: { ref: "R1" } }, result: "applied" })}\n` +
      `${JSON.stringify({ applied_at: "2026-12-10T00:01:00Z", command: { id: "2", type: "move_footprint", actor: "human", params: { ref: "R1" } }, result: "applied" })}\n`,
    "utf8",
  );
  const opened = await api(`/projects/open?path=${encodeURIComponent(temp)}`, { method: "POST" });
  const key = opened.id;

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1400, height: 1000 }, permissions: ["clipboard-read", "clipboard-write"] });
  const page = await context.newPage();
  await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const check = (name, condition, detail = "") => {
    if (!condition) throw new Error(`${name} failed ${detail}`);
    console.log(`${name}: pass`);
  };

  try {
    await page.goto(`${webBase}/project/${key}/overview`, { waitUntil: "domcontentloaded" });
    await page.getByRole("link", { name: "Agents" }).click();
    await page.getByTestId("agents-plan").waitFor({ timeout: 10000 });
    check("Agents nav and PLAN.md render", (await page.getByTestId("agents-plan").innerText()).includes("Validate agent coordination"));

    await page.getByTestId("pending-questions").waitFor({ timeout: 5000 });
    check("pending human question renders", (await page.getByTestId("pending-questions").innerText()).includes("enclosure height"));

    const actors = await page.getByTestId("actor-journal").innerText();
    check("journal grouped by actor", actors.includes("agent:coder") && actors.includes("human") && actors.includes("set_value×1"), actors);

    const brief = await page.getByTestId("agent-brief").innerText();
    check("copyable specialist brief content", brief.includes("enclosure height") && brief.includes("do not sign the gate") && brief.includes("move_footprint by human"), brief);

    await page.getByRole("button", { name: "Copy brief" }).click();
    await page.getByRole("button", { name: "Copied" }).waitFor({ timeout: 5000 });
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    check("copy brief writes clipboard", copied.includes("Open questions for human") && copied.includes("enclosure height"));
    check("Agents screen has no browser errors", pageErrors.length === 0, pageErrors.join("; "));
    console.log("agents screen validation passed");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
