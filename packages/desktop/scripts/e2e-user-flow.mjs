#!/usr/bin/env node
/* End-to-end desktop validation driven through the real Electron webview.
 *
 * This is intentionally not a unit test: it generates a new KiCad project in a
 * temporary directory, mutates it through the UI, runs KiCad-backed checks,
 * builds fabrication artifacts, validates the release package, closes the app,
 * and reopens the saved project from the desktop home screen.
 */

import { _electron as electron } from '@playwright/test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const desktopDir = path.resolve(scriptDir, '..');
const repoRoot = path.resolve(desktopDir, '../..');
const keep = process.env.PCBAI_DESKTOP_E2E_KEEP === '1';
const timeoutMs = Number(process.env.PCBAI_DESKTOP_E2E_TIMEOUT ?? 180000);

const workRoot = await fsp.mkdtemp(path.join(os.tmpdir(), 'pcbai-desktop-e2e-'));
const homeDir = path.join(workRoot, 'home');
const projectParent = path.join(workRoot, 'projects');
const projectName = `desktop-e2e-${Date.now().toString(36)}`;
const projectPath = path.join(projectParent, projectName);
const evidenceDir = process.env.PCBAI_DESKTOP_E2E_EVIDENCE
  ? path.resolve(process.env.PCBAI_DESKTOP_E2E_EVIDENCE)
  : path.join(workRoot, 'evidence');
await fsp.mkdir(homeDir, { recursive: true });
await fsp.mkdir(projectParent, { recursive: true });
await fsp.mkdir(evidenceDir, { recursive: true });

const fixtureSql = path.join(repoRoot, 'tests/fixtures/parts/fast-test-fixture-parts.sql');

const pythonCommand = process.env.PCBAI_PYTHON || 'python3';
const pythonUserSite = execFileSync(pythonCommand, ['-c', 'import site; print(site.getusersitepackages())'], { encoding: 'utf8' }).trim();
const pythonPath = [
  ...['core', 'api', 'cli', 'mcp'].map((pkg) => path.join(repoRoot, 'packages', pkg)),
  pythonUserSite,
  process.env.PYTHONPATH,
].filter(Boolean).join(path.delimiter);
const fixtureDb = path.join(workRoot, 'fast-test-fixture-parts.sqlite');
execFileSync(pythonCommand, [path.join(repoRoot, 'scripts/build-fixture-db.py'), fixtureSql, fixtureDb], { stdio: 'pipe' });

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

function projectFile(name) {
  return path.join(projectPath, name);
}

async function readApi(page, apiPath) {
  return page.evaluate(async (apiPath) => {
    const bridge = window.pcbaiDesktop;
    const response = await fetch(`${bridge.apiBase}${apiPath}`, {
      headers: { Authorization: `Bearer ${bridge.token}` },
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body?.error?.message || body?.detail || `HTTP ${response.status}`);
    return body.data ?? body;
  }, apiPath);
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(evidenceDir, `${name}.png`), fullPage: true });
}

async function launchDesktop() {
  const app = await electron.launch({
    args: ['.'],
    cwd: desktopDir,
    env: {
      ...process.env,
      HOME: homeDir,
      USERPROFILE: homeDir,
      XDG_CONFIG_HOME: path.join(homeDir, '.config'),
      XDG_CACHE_HOME: path.join(homeDir, '.cache'),
      PCBAI_PYTHON: pythonCommand,
      PCBAI_PARTS_FIXTURE: fixtureDb,
      PYTHONPATH: pythonPath,
    },
  });
  app.process()?.stderr?.on('data', (chunk) => {
    const text = String(chunk).trimEnd();
    if (text) console.error(`electron stderr: ${text}`);
  });
  app.on('close', () => console.error('electron application closed'));
  const page = await app.firstWindow();
  page.on('dialog', async (dialog) => dialog.accept());
  page.on('crash', () => console.error('desktop renderer crashed'));
  page.on('pageerror', (error) => console.error(`desktop renderer error: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error') console.error(`desktop console error: ${message.text()}`);
  });
  page.on('response', (response) => {
    if (response.status() >= 400) console.error(`desktop http ${response.status()}: ${response.url()}`);
  });
  await page.waitForLoadState('domcontentloaded');
  return { app, page };
}


function workspaceLink(page, label) {
  return page.locator('.workspace-tabs').getByRole('link', { name: new RegExp(`^${label}`) });
}

async function closeDesktop(app) {
  if (app) await app.close().catch(() => {});
}

async function clickUndo(page) {
  const response = page.waitForResponse(
    (res) => res.url().includes('/undo') && res.request().method() === 'POST',
    { timeout: 30000 },
  );
  await page.locator('.app-topbar').getByRole('button', { name: /^Undo$/ }).click();
  await response;
  await page.getByText(/Undid 1 command\./).waitFor({ timeout: 10000 });
}

let firstApp;
let secondApp;
let completed = false;
try {
  const launched = await launchDesktop();
  firstApp = launched.app;
  const page = launched.page;

  await page.getByRole('heading', { name: 'New board' }).waitFor({ timeout: 15000 });
  const spec = (await fsp.readFile(path.join(repoRoot, 'examples/fast-test/spec.yaml'), 'utf8'))
    .replace('name: fast-test', `name: ${projectName}`);
  await page.locator('#new-project-path').fill(projectPath);
  await page.getByTestId('spec-editor').fill(spec);
  await page.getByText(new RegExp(`Valid spec: ${projectName}`)).waitFor({ timeout: 10000 });
  await shot(page, '01-new-project');
  await page.getByRole('button', { name: 'Generate project' }).click();
  // Race the success message against the error alert so a generation failure
  // surfaces the server-side detail immediately instead of an opaque timeout.
  const created = page.getByText(new RegExp(`Created ${projectName}`)).waitFor({ timeout: timeoutMs });
  const failed = page.locator('[role="alert"]').first().waitFor({ timeout: timeoutMs }).then(async () => {
    const detail = await page.locator('[role="alert"]').first().textContent();
    throw new Error(`project generation failed in UI: ${detail}`);
  });
  // Attach rejection handlers up front so the loser of the race cannot crash
  // the script with an unhandled rejection after the winner has settled.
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
  await shot(page, '02-overview');

  await workspaceLink(page, 'Schematic').click();
  await page.getByRole('heading', { name: 'Schematic' }).waitFor({ timeout: 15000 });
  await page.getByText('Add component').click();
  await page.getByLabel('Library component').selectOption({ index: 1 });
  await page.getByLabel('New reference').fill('C90');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await page.getByText(/C90 inserted, placed on the PCB, and synchronized/).waitFor({ timeout: timeoutMs });

  let graph = await readApi(page, `/projects/${projectKey}/graph`);
  assert.ok(graph.components.C90, 'added component is present in the schematic graph');
  assert.ok(graph.placements.C90, 'added component is present in PCB placements');
  const pcbText = await fsp.readFile(projectFile(`${projectName}.kicad_pcb`), 'utf8');
  assert.ok(pcbText.includes('C90'), 'added reference is written to the .kicad_pcb file');
  assert.ok((pcbText.match(/\(segment/g) || []).length > 0, 'autorouted copper segments exist after sync');
  await shot(page, '03-schematic-add-part');

  await page.getByRole('button', { name: /Run ERC/ }).click();
  await page.getByText(/ERC finished with exit/).waitFor({ timeout: timeoutMs });
  const dirtyErc = countKiCadReport(projectFile(`build/pcbai/reports/erc-${projectName}.json`));
  assert.ok(dirtyErc.error >= 2, 'unwired inserted component is honestly reported by ERC');
  await page.getByRole('button', { name: /Run DRC/ }).click();
  await page.getByText(/DRC finished with exit/).waitFor({ timeout: timeoutMs });
  assert.ok(fs.existsSync(projectFile(`build/pcbai/reports/drc-${projectName}.json`)), 'DRC report exists');

  // The web UI deliberately leaves wire/label editing to KiCad. Undo both the
  // autoroute sync and insertion to return to the fully connected generated board.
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
  await shot(page, '04-board');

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
  try {
    await page.getByTestId('three-viewer').waitFor({ state: 'visible', timeout: timeoutMs });
  } catch (error) {
    const text = await page.locator('body').textContent().catch(() => 'body unavailable');
    throw new Error(`3D viewer did not become ready. Body excerpt: ${text?.slice(0, 1200)}`, { cause: error });
  }
  await shot(page, '05-3d');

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
  await shot(page, '06-manufacture-release');

  await closeDesktop(firstApp);
  firstApp = null;

  const reopened = await launchDesktop();
  secondApp = reopened.app;
  const reopenedPage = reopened.page;
  await reopenedPage.getByRole('link', { name: projectName }).first().waitFor({ timeout: 15000 });
  await shot(reopenedPage, '07-reopened-projects');
  await reopenedPage.getByRole('link', { name: projectName }).first().click();
  await reopenedPage.waitForURL(/\/overview/, { timeout: 10000 });
  await workspaceLink(reopenedPage, 'PCB').click();
  await reopenedPage.locator('select[aria-label="Footprint"] option', { hasText: originalRef }).first().waitFor({ state: 'attached', timeout: 30000 });
  await closeDesktop(secondApp);
  secondApp = null;

  const summary = {
    ok: true,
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
  await closeDesktop(firstApp);
  await closeDesktop(secondApp);
  if (keep || !completed) {
    console.error(`kept e2e workspace: ${workRoot}`);
  } else {
    await fsp.rm(workRoot, { recursive: true, force: true });
  }
}
