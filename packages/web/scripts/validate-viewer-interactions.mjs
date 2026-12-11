#!/usr/bin/env node
// Live GUI validation for the A6 viewer interactions. It copies fast-test to a
// temporary project, so journal/undo checks never mutate the committed example.

import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const apiBase = process.env.PCBAI_API ?? "http://127.0.0.1:8765";
const webBase = process.env.PCBAI_WEB ?? "http://127.0.0.1:5173";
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
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "pcbai-viewer-validation-"));
  const source = path.join(repoRoot, "examples", "fast-test");
  await fs.cp(source, temp, {
    recursive: true,
    filter: (src) => !/(^|[\\/])(\.pcbai|build|order)([\\/]|$)/.test(src) && !src.endsWith("fixture-parts.sqlite"),
  });
  const pcbPath = path.join(temp, "fast-test.kicad_pcb");
  const pcb = await fs.readFile(pcbPath, "utf8");
  await fs.writeFile(
    pcbPath,
    pcb.replace("${KICAD10_3DMODEL_DIR}/Package_TO_SOT_SMD.3dshapes/SOT-223.step", "${KIPRJMOD}/missing-validation-model.step"),
  );

  const opened = await api(`/projects/open?path=${encodeURIComponent(temp)}`, { method: "POST" });
  const key = opened.id;
  await api(`/projects/${key}/3d-model/export`, { method: "POST", body: "{}" });

  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  await page.addInitScript((value) => window.localStorage.setItem("pcbai-api-token", value), token);
  const results = [];
  const check = (name, condition, detail = "") => {
    if (!condition) throw new Error(`${name} failed ${detail}`);
    results.push(`${name}: pass`);
    console.log(`${name}: pass`);
  };

  try {
    await page.goto(`${webBase}/project/${key}/board`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => document.querySelector("kicanvas-embed")?.shadowRoot?.querySelector("kc-board-app")?.viewer?.document, undefined, { timeout: 15000 });
    await page.waitForTimeout(800);
    const boardClick = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      const fp = viewer.board.find_footprint("R1");
      const rect = viewer.canvas.getBoundingClientRect();
      const screen = viewer.viewport.camera.world_to_screen(fp.bbox.center.copy());
      return { x: rect.left + screen.x, y: rect.top + screen.y, width: viewer.viewport.camera.bbox.w };
    });
    check("board object zoom", boardClick.width < 100, `camera width ${boardClick.width}`);

    const viewerShot = page.locator('[data-testid="board-viewer"]');
    const baselineCanvas = await viewerShot.screenshot();
    await page.getByRole("button", { name: /^GND\s/ }).click();
    await page.waitForTimeout(700);
    const highlightedCanvas = await viewerShot.screenshot();
    check("KiCad 10 net highlight", !highlightedCanvas.equals(baselineCanvas), "canvas pixels did not change");

    await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      viewer.flip_view();
    });
    await page.waitForTimeout(700);
    await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      viewer.flip_view();
    });
    await page.waitForTimeout(700);
    const flipRoundTripCanvas = await viewerShot.screenshot();
    check("net highlight survives board flips", flipRoundTripCanvas.equals(highlightedCanvas), "overlay disappeared after flip round trip");

    const clickedNet = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      const item = Array.from(viewer.board.items()).find((candidate) => candidate.netname && candidate.netname !== "GND" && candidate.start && candidate.end);
      viewer.handleItemClick(item);
      return item.netname;
    });
    await page.waitForTimeout(700);
    const clickedNetText = await page.locator('[data-testid="net-find-result"] strong').textContent();
    check("copper click synchronizes net inspector", clickedNetText === `Net ${clickedNet}`, `got ${clickedNetText}, expected Net ${clickedNet}`);

    await page.keyboard.press("Escape");
    await page.waitForTimeout(700);
    const traceClearedCanvas = await viewerShot.screenshot();
    check("copper click net clears", traceClearedCanvas.equals(baselineCanvas), "trace overlay remained after Escape");

    const crossingPick = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      const segments = Array.from(viewer.board.items()).filter((candidate) => candidate.netname && candidate.start && candidate.end && !candidate.mid);
      const target = segments[0];
      const overlapping = segments.find((candidate) => candidate !== target && candidate.netname !== target.netname);
      const point = {
        x: (target.start.x + target.end.x) / 2,
        y: (target.start.y + target.end.y) / 2,
      };
      viewer.on_pick(point, [{ bbox: { context: overlapping } }, { bbox: { context: target } }]);
      return { expected: target.netname, overlapping: overlapping.netname };
    });
    await page.waitForTimeout(700);
    const crossingNetText = await page.locator('[data-testid="net-find-result"] strong').textContent();
    check("overlapping trace pick uses geometry", crossingNetText === `Net ${crossingPick.expected}`, `got ${crossingNetText}, expected Net ${crossingPick.expected} rather than ${crossingPick.overlapping}`);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(700);

    const legacyNumberedItems = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      let count = 0;
      const mutate = (item) => {
        if (item.net === "GND") {
          item.net = 7;
          count += 1;
        } else if (item.net?.name === "GND") {
          item.net = { number: 7, name: "GND" };
          count += 1;
        }
        if (typeof item.items === "function") {
          for (const child of item.items()) mutate(child);
        }
      };
      for (const item of viewer.board.items()) mutate(item);
      viewer.board.nets = [{ number: 7, name: "GND" }];
      return count;
    });
    check("legacy fixture has numbered GND copper", legacyNumberedItems > 0, `got ${legacyNumberedItems}`);
    const legacyNetName = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      return Array.from(viewer.board.items()).find((item) => item.net === 7)?.netname;
    });
    check("legacy netname lookup uses net number", legacyNetName === "GND", `got ${legacyNetName}`);
    await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      viewer.highlight_net("GND");
    });
    await page.waitForTimeout(700);
    const legacyHighlightedCanvas = await viewerShot.screenshot();
    check("legacy net name resolves numbered copper", legacyHighlightedCanvas.equals(highlightedCanvas), "numbered copper did not repaint like the KiCad 10 net");

    await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-board-app").viewer;
      viewer.highlight_net(null);
    });
    await page.keyboard.press("Escape");
    await page.waitForTimeout(700);
    const clearedCanvas = await viewerShot.screenshot();
    check("net highlight clears", clearedCanvas.equals(baselineCanvas), "overlay remained after Escape");

    await page.goto(`${webBase}/project/${key}/board?net=GND`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => document.querySelector("kicanvas-embed")?.shadowRoot?.querySelector("kc-board-app")?.viewer?.document, undefined, { timeout: 15000 });
    await page.waitForFunction(() => !window.location.search.includes("net="), undefined, { timeout: 10000 });
    await page.waitForTimeout(700);
    const linkedHighlightCanvas = await viewerShot.screenshot();
    check("query net link highlights", !linkedHighlightCanvas.equals(baselineCanvas), "canvas pixels did not change");
    check("query net link is consumed", !page.url().includes("net=GND"), page.url());
    await page.keyboard.press("Escape");
    await page.waitForTimeout(700);
    const linkedClearedCanvas = await viewerShot.screenshot();
    check("query net highlight clears", linkedClearedCanvas.equals(baselineCanvas), "query-selected overlay remained after Escape");

    await page.mouse.click(boardClick.x, boardClick.y);
    await page.waitForTimeout(500);
    const boardSelected = await page.locator('[data-testid="placement-panel"] h3').textContent();
    check("board click select", boardSelected === "R1", `got ${boardSelected}`);

    const before = (await api(`/projects/${key}/graph`)).placements.R1.x_mm;
    await page.getByRole("button", { name: "→ 0.1" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Re-run DRC"), undefined, { timeout: 30000 });
    const afterNudge = (await api(`/projects/${key}/graph`)).placements.R1.x_mm;
    check("board nudge journaled", Math.abs(afterNudge - before - 0.1) < 0.0001, `${before} -> ${afterNudge}`);
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });
    const afterUndo = (await api(`/projects/${key}/graph`)).placements.R1.x_mm;
    check("board undo", Math.abs(afterUndo - before) < 0.0001, `${afterUndo} != ${before}`);

    await page.getByLabel("Rotation°").fill("45");
    await page.getByRole("button", { name: "→ 0.1" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Re-run DRC"), undefined, { timeout: 30000 });
    const afterTypedRotationNudge = (await api(`/projects/${key}/graph`)).placements.R1;
    check("nudge ignores unapplied rotation edit", Math.abs(afterTypedRotationNudge.rotation_deg) < 0.0001, `got ${afterTypedRotationNudge.rotation_deg}`);
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });
    await page.getByLabel("Rotation°").fill("0");
    check(
      "board numeric/side inspector fields",
      await page.getByLabel("X mm").isVisible() && await page.getByLabel("Y mm").isVisible() && await page.getByLabel("Rotation°").isVisible() && await page.getByLabel("Side").isVisible(),
    );

    await page.getByRole("button", { name: "Rotate 90°" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Re-run DRC"), undefined, { timeout: 30000 });
    const afterRotate = (await api(`/projects/${key}/graph`)).placements.R1.rotation_deg;
    check("board rotate 90 journaled", Math.abs(afterRotate - 90) < 0.0001, `got ${afterRotate}`);
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });

    await page.getByTestId("placement-panel").getByRole("button", { name: "Flip" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Re-run DRC"), undefined, { timeout: 30000 });
    const afterFlip = (await api(`/projects/${key}/graph`)).placements.R1.side;
    check("board flip journaled", afterFlip === "Bottom", `got ${afterFlip}`);
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });

    await page.goto(`${webBase}/project/${key}/schematic`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => document.querySelector("kicanvas-embed")?.shadowRoot?.querySelector("kc-schematic-app")?.viewer?.document, undefined, { timeout: 15000 });
    await page.waitForTimeout(800);
    const schematicClick = await page.evaluate(() => {
      const viewer = document.querySelector("kicanvas-embed").shadowRoot.querySelector("kc-schematic-app").viewer;
      const symbol = viewer.schematic.find_symbol("R1");
      const bbox = [...viewer.layers.query_item_bboxes(symbol)][0];
      const rect = viewer.canvas.getBoundingClientRect();
      const screen = viewer.viewport.camera.world_to_screen(bbox.center.copy());
      return { x: rect.left + screen.x, y: rect.top + screen.y, width: viewer.viewport.camera.bbox.w };
    });
    await page.mouse.click(schematicClick.x, schematicClick.y);
    await page.waitForTimeout(500);
    const schematicSelected = await page.locator('[data-testid="component-panel"] h3').first().textContent();
    check("schematic click select", schematicSelected === "R1", `got ${schematicSelected}`);
    check("schematic pins table", await page.locator('[data-testid="component-panel"] table').first().isVisible());

    await page.getByLabel("Do not populate").setChecked(true);
    await page.getByRole("button", { name: "Apply structured edit" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Edit applied"), undefined, { timeout: 10000 });
    const dnpText = await fs.readFile(path.join(temp, "fast-test.kicad_sch"), "utf8");
    check("schematic DNP journaled", dnpText.includes("(dnp yes)"));
    await page.getByTestId("component-panel").getByLabel("Value").fill("draft 10k");
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });
    check("schematic undo refreshes inputs", !(await page.getByLabel("Do not populate").isChecked()));
    check("schematic undo preserves drafts", (await page.getByTestId("component-panel").getByLabel("Value").inputValue()) === "draft 10k");
    await page.getByTestId("component-panel").getByLabel("Value").fill("10k");

    await page.getByLabel("Part search").fill("resistor");
    await page.getByRole("button", { name: "Search" }).click();
    await page.waitForSelector('[data-testid="schematic-part-search"] tbody tr', { timeout: 20000 });
    const searchLcsc = await page.locator('[data-testid="schematic-part-search"] tbody tr td').first().textContent();
    check("schematic supplier search", Boolean(searchLcsc?.startsWith("C")), `got ${searchLcsc}`);
    await page.locator('[data-testid="schematic-part-search"] button').first().click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Assigned"), undefined, { timeout: 10000 });
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });

    await page.getByRole("button", { name: "Load alternatives" }).click();
    await page.waitForSelector('[data-testid="schematic-alternatives"] tbody tr', { timeout: 20000 });
    await page.locator('[data-testid="schematic-alternatives"] button').first().click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Swapped"), undefined, { timeout: 10000 });
    const journal = await api(`/projects/${key}/journal`);
    check("schematic alternative swap journal type", journal.at(-1)?.command?.type === "swap_part", `got ${journal.at(-1)?.command?.type}`);
    await page.locator(".side-panel").getByRole("button", { name: "Undo" }).click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("undone"), undefined, { timeout: 10000 });

    await page.goto(`${webBase}/project/${key}/3d`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector('[data-testid="three-viewer"] canvas', { timeout: 20000 });
    await page.waitForSelector('[data-testid="missing-models"] tbody tr', { timeout: 10000 });
    const missingRef = await page.locator('[data-testid="missing-models"] tbody tr td').first().textContent();
    check("3D footprint missing-model list", missingRef === "U2", `got ${missingRef}`);
    await page.locator('[data-testid="missing-models"] button').first().click();
    await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes("Highlighted U2"), undefined, { timeout: 5000 });
    await page.getByRole("button", { name: "Top", exact: true }).click();
    await page.getByRole("button", { name: "Bottom", exact: true }).click();
    await page.getByRole("button", { name: "Iso", exact: true }).click();
    check("3D highlight and presets", true);
    await page.screenshot({ path: path.join(temp, "viewer-validation.png"), fullPage: true });

    console.log(`validation screenshot: ${path.join(temp, "viewer-validation.png")}`);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
