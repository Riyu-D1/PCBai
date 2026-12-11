#!/usr/bin/env node
/* End-to-end verification of the INSTALLED PCBai.app on macOS.
 *
 * The packaged app is spawned directly with a remote-debugging port and driven
 * over CDP. This is deliberately not playwright's electron.launch: on macOS the
 * CDP websocket connect in electron.launch hangs against the packaged binary
 * for not-yet-isolated reasons, while a plain child spawn + connectOverCDP is
 * reliable. The flow mirrors e2e-user-flow.mjs: generate, mutate, ERC/DRC,
 * undo, 3D, gate, release check, close, reopen — against the real user
 * environment (real parts snapshot cache), which is the point of an
 * installed-app proof.
 *
 * usage: node scripts/verify-installed-macos.mjs [/Applications/PCBai.app/Contents/MacOS/PCBai]
 */

import { chromium } from '@playwright/test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const desktopDir = path.resolve(scriptDir, '..');
const repoRoot = path.resolve(desktopDir, '../..');
const executable = process.argv[2] || '/Applications/PCBai.app/Contents/MacOS/PCBai';
const timeoutMs = Number(process.env.PCBAI_VERIFY_TIMEOUT ?? 300000);
const debugPort = 16500 + Math.floor(Math.random() * 400);

const workRoot = await fsp.mkdtemp(path.join(os.tmpdir(), 'pcbai-installed-verify-'));
const projectParent = path.join(workRoot, 'projects');
const projectName = `installed-verify-${Date.now().toString(36)}`;
const projectPath = path.join(projectParent, projectName);
const evidenceDir = process.env.PCBAI_VERIFY_EVIDENCE
  ? path.resolve(process.env.PCBAI_VERIFY_EVIDENCE)
  : path.join(repoRoot, 'docs', 'screenshots', 'macos');
await fsp.mkdir(projectParent, { recursive: true });
await fsp.mkdir(evidenceDir, { recursive: true });

const projectFile = (...parts) => path.join(projectPath, ...parts);

function countKiCadReport(reportPath) {
  const data = JSON.parse(fs.readFileSync(reportPath, 'utf8'));
  const buckets = { error: 0, warning: 0, info: 0 };
  const visit = (value) => {
    if (Array.isArray(value)) {
      for (const item of value) visit(item);
      return;
    }
    if (!value || typeof value !== 'object') return;
    if (typeof value.severity === 'string' && (value.type || value.description)) {
      const key = value.severity.toLowerCase();
      if (key in buckets) buckets[key] += 1;
    }
    for (const child of Object.values(value)) visit(child);
  };
  visit(data.violations ?? data.sheets ?? []);
  return buckets;
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(evidenceDir, `${name}.png`), fullPage: true });
}

async function launchInstalled() {
  const stderrLog = path.join(workRoot, `app-${debugPort}.log`);
  const stderrStream = fs.createWriteStream(stderrLog);
  const child = spawn(executable, [`--remote-debugging-port=${debugPort}`], {
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  child.stderr.pipe(stderrStream);
  // wait for the CDP endpoint to answer
  const deadline = Date.now() + 60000;
  for (;;) {
    try {
      const response = await fetch(`http://127.0.0.1:${debugPort}/json/version`);
      if (response.ok) break;
    } catch {}
    if (Date.now() > deadline) throw new Error('installed app CDP endpoint did not come up in 60 s');
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  let browser;
  let lastConnectError;
  for (let attempt = 0; attempt < 12 && !browser; attempt += 1) {
    try {
      browser = await chromium.connectOverCDP(`http://127.0.0.1:${debugPort}`, { timeout: 8000 });
    } catch (error) {
      lastConnectError = error;
      await new Promise((resolve) => setTimeout(resolve, 1500));
    }
  }
  if (!browser) throw new Error(`CDP connect failed after retries: ${lastConnectError?.message}`);
  // the main window may take a moment after the endpoint appears
  let page;
  const pageDeadline = Date.now() + 30000;
  for (;;) {
    page = browser.contexts().flatMap((c) => c.pages())[0];
    if (page) break;
    if (Date.now() > pageDeadline) throw new Error('no renderer page appeared in 30 s');
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  page.on('dialog', async (dialog) => dialog.accept());
  page.on('pageerror', (error) => console.error(`renderer error: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error') console.error(`console error: ${message.text()}`);
  });
  await page.waitForLoadState('domcontentloaded');
  return {
    child,
    browser,
    page,
    async close() {
      await browser.close().catch(() => {});
      child.kill('SIGTERM');
      await new Promise((resolve) => setTimeout(resolve, 1500));
      if (!child.killed) child.kill('SIGKILL');
    },
  };
}

async function readApi(page, route) {
  return page.evaluate(async (route) => {
    const bridge = window.pcbaiDesktop;
    const response = await fetch(`${bridge.apiBase}${route}`, { headers: { Authorization: `Bearer ${bridge.token}` } });
    const body = await response.json();
    if (!response.ok || !body.ok) throw new Error(`${route}: ${body.error?.message ?? response.status}`);
    return body.data;
  }, route);
}

function workspaceLink(page, label) {
  return page.locator('.workspace-tabs').getByRole('link', { name: new RegExp(`^${label}`) });
}

async function clickUndo(page) {
  const response = page.waitForResponse(
    (res) => res.url().includes('/undo') && res.request().method() === 'POST',
    { timeout: 30000 },
  );
  await page.locator('.app-topbar').getByRole('button', { name: /^Undo$/ }).click();
  await response;
  await page.getByText(/Undid 1 command\./).waitFor({ timeout: 30000 });
}

let firstApp;
let secondApp;
let completed = false;
try {
  const launched = await launchInstalled();
  firstApp = launched;
  const page = launched.page;

  await page.getByRole('heading', { name: 'New board' }).waitFor({ timeout: 30000 });
  await shot(page, 'macos-01-projects-home');
  const spec = (await fsp.readFile(path.join(repoRoot, 'examples/fast-test/spec.yaml'), 'utf8'))
    .replace('name: fast-test', `name: ${projectName}`);
  await page.locator('#new-project-path').fill(projectPath);
  await page.getByTestId('spec-editor').fill(spec);
  await page.getByText(new RegExp(`Valid spec: ${projectName}`)).waitFor({ timeout: 10000 });
  await page.getByRole('button', { name: 'Generate project' }).click();
  const created = page.getByText(new RegExp(`Created ${projectName}`)).waitFor({ timeout: timeoutMs });
  const failed = page.locator('[role="alert"]').first().waitFor({ timeout: timeoutMs }).then(async () => {
    const detail = await page.locator('[role="alert"]').first().textContent();
    throw new Error(`project generation failed in UI: ${detail}`);
  });
  const guardedCreated = created.catch((error) => ({ createdFailed: error }));
  const guardedFailed = failed.catch((error) => ({ generationError: error }));
  const winner = await Promise.race([guardedCreated, guardedFailed]);
  if (winner?.generationError) throw winner.generationError;
  if (winner?.createdFailed) throw winner.createdFailed;
  assert.ok(fs.existsSync(projectFile(`${projectName}.kicad_sch`)), 'generated schematic exists on disk');
  assert.ok(fs.existsSync(projectFile(`${projectName}.kicad_pcb`)), 'generated board exists on disk');

  await page.getByRole('link', { name: projectName }).first().click();
  await page.waitForURL(/\/overview/, { timeout: 10000 });
  const projectKey = page.url().match(/#\/project\/([^/]+)\//)?.[1];
  assert.ok(projectKey, 'project key is present in the desktop route');
  await shot(page, 'macos-02-overview');

  await workspaceLink(page, 'Schematic').click();
  await page.getByRole('heading', { name: 'Schematic' }).waitFor({ timeout: 15000 });
  await page.getByText('Add component').click();
  await page.getByLabel('Library component').selectOption({ index: 1 });
  await page.getByLabel('New reference').fill('C90');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  const inserted = page.getByText(/C90 inserted, placed on the PCB, and synchronized/).waitFor({ timeout: timeoutMs });
  const insertAlert = page.locator('[role="alert"]').first().waitFor({ timeout: timeoutMs }).then(async () => {
    const detail = await page.locator('[role="alert"]').first().textContent();
    throw new Error(`insert/sync failed in UI: ${detail}`);
  });
  const insertWinner = await Promise.race([inserted.catch((error) => ({ insertTimeout: error })), insertAlert.catch((error) => ({ insertError: error }))]);
  if (insertWinner?.insertError) throw insertWinner.insertError;
  if (insertWinner?.insertTimeout) throw insertWinner.insertTimeout;

  let graph = await readApi(page, `/projects/${projectKey}/graph`);
  assert.ok(graph.components.C90, 'added component is present in the schematic graph');
  assert.ok(graph.placements.C90, 'added component is present in PCB placements');
  const pcbText = await fsp.readFile(projectFile(`${projectName}.kicad_pcb`), 'utf8');
  assert.ok(pcbText.includes('C90'), 'added reference is written to the .kicad_pcb file');
  assert.ok((pcbText.match(/\(segment/g) || []).length > 0, 'autorouted copper segments exist after sync');
  await shot(page, 'macos-03-schematic');

  await page.getByRole('button', { name: /Run ERC/ }).click();
  await page.getByText(/ERC finished with exit/).waitFor({ timeout: timeoutMs });
  const dirtyErc = countKiCadReport(projectFile(`build/pcbai/reports/erc-${projectName}.json`));
  assert.ok(dirtyErc.error >= 2, 'unwired inserted component is honestly reported by ERC');
  await page.getByRole('button', { name: /Run DRC/ }).click();
  await page.getByText(/DRC finished with exit/).waitFor({ timeout: timeoutMs });
  assert.ok(fs.existsSync(projectFile(`build/pcbai/reports/drc-${projectName}.json`)), 'DRC report exists');

  await clickUndo(page);
  await clickUndo(page);
  graph = await readApi(page, `/projects/${projectKey}/graph`);
  assert.equal(graph.components.C90, undefined, 'undo removes the added schematic component');
  assert.equal(graph.placements.C90, undefined, 'undo removes the added PCB placement');

  await page.getByRole('button', { name: /Run ERC/ }).click();
  await page.getByText(/ERC finished with exit/).waitFor({ timeout: timeoutMs });
  const cleanErc = countKiCadReport(projectFile(`build/pcbai/reports/erc-${projectName}.json`));
  assert.equal(cleanErc.error, 0, `clean generated board ERC errors: ${JSON.stringify(cleanErc)}`);
  await page.getByRole('button', { name: /Run DRC/ }).click();
  await page.getByText(/DRC finished with exit/).waitFor({ timeout: timeoutMs });
  const cleanDrc = countKiCadReport(projectFile(`build/pcbai/reports/drc-${projectName}.json`));
  assert.equal(cleanDrc.error, 0, `clean generated board DRC errors: ${JSON.stringify(cleanDrc)}`);

  await workspaceLink(page, 'PCB').click();
  await page.getByRole('heading', { name: 'Board' }).waitFor({ timeout: 15000 });
  const originalRef = Object.keys(graph.placements).sort()[0];
  assert.ok(originalRef, 'generated board has placements');
  await page.locator('select[aria-label="Footprint"] option', { hasText: originalRef }).first().waitFor({ state: 'attached', timeout: 30000 });
  await shot(page, 'macos-04-board');

  await workspaceLink(page, '3D').click();
  await page.getByRole('heading', { name: '3D' }).waitFor({ timeout: 15000 });
  const exportButton = page.getByRole('button', { name: 'Export board.glb with kicad-cli' });
  if (await exportButton.waitFor({ state: 'visible', timeout: 20000 }).then(() => true).catch(() => false)) {
    const exportResponse = page.waitForResponse((res) => res.url().includes('/3d-model/export'), { timeout: timeoutMs });
    await exportButton.click();
    const exportResult = await exportResponse;
    const exportBody = await exportResult.json();
    assert.equal(exportBody?.data?.exists, true, `3D export response: ${JSON.stringify(exportBody)}`);
  }
  await page.getByTestId('three-viewer').waitFor({ state: 'visible', timeout: timeoutMs });
  await shot(page, 'macos-05-3d');

  await workspaceLink(page, 'Manufacture').click();
  await page.getByRole('heading', { name: 'Order gate' }).waitFor({ timeout: 15000 });
  const gateResponse = page.waitForResponse(
    (res) => res.url().includes('/gate/run') && res.request().method() === 'POST',
    { timeout: timeoutMs },
  );
  await page.getByRole('button', { name: 'Run gate / build artifacts' }).click();
  const gateResult = await gateResponse;
  const gateBody = await gateResult.json();
  console.error(`gate run http ${gateResult.status()}: status=${gateBody?.data?.status ?? 'none'} error=${gateBody?.error?.message ?? 'none'}`);
  assert.equal(gateResult.status(), 200, `gate run response: ${JSON.stringify(gateBody).slice(0, 1000)}`);
  await page.getByRole('button', { name: 'Gerbers zip' }).waitFor({ timeout: timeoutMs });
  await page.getByRole('button', { name: 'JLC BOM CSV' }).waitFor({ timeout: 10000 });
  await page.getByRole('button', { name: 'JLC CPL CSV' }).waitFor({ timeout: 10000 });
  await page.getByRole('button', { name: 'Manifest' }).waitFor({ timeout: 10000 });

  const report = JSON.parse(await fsp.readFile(projectFile('build/pcbai/gate/gate-report.json'), 'utf8'));
  assert.equal(report.status, 'ready_for_signoff', `gate status: ${report.status}; blockers: ${JSON.stringify(report.blocking)}`);
  assert.ok(fs.existsSync(report.artifacts.gerbers_zip), 'gerber zip artifact exists');
  assert.ok(fs.existsSync(report.artifacts.bom_csv), 'JLC BOM CSV artifact exists');
  assert.ok(fs.existsSync(report.artifacts.cpl_csv), 'JLC CPL CSV artifact exists');
  assert.ok(fs.existsSync(report.artifacts.manifest), 'release manifest exists');

  await page.getByRole('button', { name: 'Check release package' }).click();
  await page.getByTestId('release-check-result').waitFor({ timeout: 30000 });
  const releaseText = await page.getByTestId('release-check-result').textContent();
  assert.match(releaseText || '', /ready for JLCPCB upload/, releaseText || 'release check produced no result');
  await shot(page, 'macos-06-manufacture-release');

  await firstApp.close();
  firstApp = null;

  const reopened = await launchInstalled();
  secondApp = reopened;
  const reopenedPage = reopened.page;
  await reopenedPage.getByRole('link', { name: projectName }).first().waitFor({ timeout: 30000 });
  await shot(reopenedPage, 'macos-07-reopened-projects');
  await reopenedPage.getByRole('link', { name: projectName }).first().click();
  await reopenedPage.waitForURL(/\/overview/, { timeout: 10000 });
  await workspaceLink(reopenedPage, 'PCB').click();
  await reopenedPage.locator('select[aria-label="Footprint"] option', { hasText: originalRef }).first().waitFor({ state: 'attached', timeout: 30000 });
  await secondApp.close();
  secondApp = null;

  const summary = {
    ok: true,
    executable,
    project: projectPath,
    evidence: evidenceDir,
    checks: {
      added_ref: 'C90',
      dirty_erc: dirtyErc,
      clean_erc: cleanErc,
      clean_drc: cleanDrc,
      gate_status: report.status,
      release_check: 'ready_for_jlcpcb_upload',
      reopened_project: true,
    },
  };
  console.log(JSON.stringify(summary, null, 2));
  completed = true;
} finally {
  if (firstApp) await firstApp.close().catch(() => {});
  if (secondApp) await secondApp.close().catch(() => {});
  if (!completed) console.error(`kept verification workspace: ${workRoot}`);
}
