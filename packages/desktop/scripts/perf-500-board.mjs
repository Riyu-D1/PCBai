#!/usr/bin/env node
/* Desktop responsiveness measurement for a synthetic 4-layer 500+ component board.
 * The board is a benchmark fixture, not a hardware-validated design.
 */

import { _electron as electron } from '@playwright/test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const desktopDir = path.resolve(scriptDir, '..');
const repoRoot = path.resolve(desktopDir, '../..');
const keep = process.env.PCBAI_DESKTOP_PERF_KEEP === '1';
const timeoutMs = Number(process.env.PCBAI_DESKTOP_PERF_TIMEOUT ?? 300000);
const componentCount = Number(process.env.PCBAI_DESKTOP_PERF_COMPONENTS ?? 520);
const workRoot = await fsp.mkdtemp(path.join(os.tmpdir(), 'pcbai-desktop-perf-'));
const homeDir = path.join(workRoot, 'home');
const evidenceDir = process.env.PCBAI_DESKTOP_PERF_EVIDENCE
  ? path.resolve(process.env.PCBAI_DESKTOP_PERF_EVIDENCE)
  : await fsp.mkdtemp(path.join(os.tmpdir(), 'pcbai-desktop-perf-evidence-'));
await fsp.mkdir(homeDir, { recursive: true });
await fsp.mkdir(evidenceDir, { recursive: true });

const pythonCommand = process.env.PCBAI_PYTHON || 'python3';
const pythonUserSite = execFileSync(pythonCommand, ['-c', 'import site; print(site.getusersitepackages())'], { encoding: 'utf8' }).trim();
const pythonPath = [
  ...['core', 'api', 'cli', 'mcp'].map((pkg) => path.join(repoRoot, 'packages', pkg)),
  pythonUserSite,
  process.env.PYTHONPATH,
].filter(Boolean).join(path.delimiter);

function now() {
  return Number(process.hrtime.bigint() / 1000000n);
}

function workspaceLink(page, label) {
  return page.locator('.workspace-tabs').getByRole('link', { name: new RegExp(`^${label}`) });
}

async function measure(label, fn, timings) {
  const started = now();
  await fn();
  timings[label] = now() - started;
  console.error(`measured ${label}: ${timings[label]}ms`);
}

function sampleFrames(page, durationMs = 1500) {
  return page.evaluate((duration) => new Promise((resolve) => {
    const samples = [];
    let last = performance.now();
    const stop = last + duration;
    const tick = (time) => {
      samples.push(time - last);
      last = time;
      if (time < stop) requestAnimationFrame(tick);
      else resolve(samples.slice(1));
    };
    requestAnimationFrame(tick);
  }), durationMs);
}

function frameMetrics(samples) {
  const sortedFrames = [...samples].sort((a, b) => a - b);
  const percentile = (portion) => sortedFrames[Math.min(sortedFrames.length - 1, Math.floor(sortedFrames.length * portion))];
  return {
    median: Math.round(percentile(0.5) * 10) / 10,
    p95: Math.round(percentile(0.95) * 10) / 10,
    max: Math.round(Math.max(...samples) * 10) / 10,
  };
}

let app;
let completed = false;
try {
  const projectPath = path.join(workRoot, 'fixture');
  const fixtureText = execFileSync(pythonCommand, [
    path.join(repoRoot, 'scripts/build-large-fixture.py'),
    projectPath,
    '--components', String(componentCount),
  ], {
    encoding: 'utf8',
    env: { ...process.env, PYTHONPATH: pythonPath },
    timeout: timeoutMs,
  });
  const benchmark = JSON.parse(fixtureText);
  console.error(`fixture ready: ${benchmark.components} components, ${benchmark.copper_layers} copper layers`);
  assert.equal(benchmark.copper_layers, 4);
  if (componentCount === 520) assert.ok(benchmark.components >= 500, `expected 500+ components, got ${benchmark.components}`);

  app = await electron.launch({
    args: ['.'],
    cwd: desktopDir,
    env: {
      ...process.env,
      HOME: homeDir,
      USERPROFILE: homeDir,
      XDG_CONFIG_HOME: path.join(homeDir, '.config'),
      XDG_CACHE_HOME: path.join(homeDir, '.cache'),
      PCBAI_PYTHON: pythonCommand,
      PYTHONPATH: pythonPath,
    },
  });
  const page = await app.firstWindow();
  await page.waitForLoadState('domcontentloaded');
  await page.getByRole('heading', { name: 'New board' }).waitFor({ timeout: 15000 });
  console.error('desktop home ready');

  const timings = {};
  await page.locator('#project-path').fill(projectPath);
  console.error(`opening fixture project: ${projectPath}`);
  await measure('open_project_ms', async () => {
    await page.getByRole('button', { name: 'Open' }).click();
    await page.getByRole('link', { name: 'perf500' }).first().waitFor({ timeout: timeoutMs });
  }, timings);
  await measure('overview_ms', async () => {
    await page.getByRole('link', { name: 'perf500' }).first().click();
    await page.waitForURL(/\/overview/, { timeout: timeoutMs });
    await page.getByTestId('graph-stats').waitFor({ state: 'visible', timeout: timeoutMs });
  }, timings);
  await measure('schematic_workspace_ms', async () => {
    await workspaceLink(page, 'Schematic').click();
    await page.locator('[data-testid="schematic-viewer"][data-kicanvas-loaded="true"]').waitFor({ state: 'visible', timeout: timeoutMs });
  }, timings);
  let pcbLoadFramePromise;
  await measure('pcb_workspace_ms', async () => {
    pcbLoadFramePromise = sampleFrames(page, 2000);
    await workspaceLink(page, 'PCB').click();
    await page.locator('[data-testid="board-viewer"][data-kicanvas-loaded="true"]').waitFor({ state: 'visible', timeout: timeoutMs });
  }, timings);
  const pcbLoadFrames = frameMetrics(await pcbLoadFramePromise);
  timings.pcb_load_frame_median_ms = pcbLoadFrames.median;
  timings.pcb_load_frame_p95_ms = pcbLoadFrames.p95;
  timings.pcb_load_frame_max_ms = pcbLoadFrames.max;
  await measure('workspace_roundtrip_ms', async () => {
    await workspaceLink(page, 'Schematic').click();
    await page.locator('[data-testid="schematic-viewer"][data-kicanvas-loaded="true"]').waitFor({ state: 'visible', timeout: timeoutMs });
    await workspaceLink(page, 'PCB').click();
    await page.locator('[data-testid="board-viewer"][data-kicanvas-loaded="true"]').waitFor({ state: 'visible', timeout: timeoutMs });
  }, timings);
  console.error(`workspace timings: ${JSON.stringify(timings)}`);
  await page.screenshot({ path: path.join(evidenceDir, 'perf500-board.png'), fullPage: true });

  const steadyFrames = frameMetrics(await sampleFrames(page, 600));
  timings.frame_median_ms = steadyFrames.median;
  timings.frame_p95_ms = steadyFrames.p95;
  timings.frame_max_ms = steadyFrames.max;

  const graph = await page.evaluate(async () => {
    const bridge = window.pcbaiDesktop;
    const projects = await (await fetch(`${bridge.apiBase}/projects`, { headers: { Authorization: `Bearer ${bridge.token}` } })).json();
    const key = projects.data[0].id ?? projects.data[0].name;
    const started = performance.now();
    const response = await fetch(`${bridge.apiBase}/projects/${encodeURIComponent(key)}/graph`, { headers: { Authorization: `Bearer ${bridge.token}` } });
    const body = await response.json();
    return { elapsed_ms: Math.round(performance.now() - started), components: Object.keys(body.data.components).length };
  });
  assert.equal(graph.components, benchmark.components);

  const summary = {
    ok: true,
    benchmark,
    desktop: {
      ...timings,
      graph_api_ms: graph.elapsed_ms,
      evidence: evidenceDir,
    },
  };
  await fsp.writeFile(path.join(evidenceDir, 'perf500-summary.json'), `${JSON.stringify(summary, null, 2)}\n`, 'utf8');
  console.log(JSON.stringify(summary, null, 2));
  completed = true;
} finally {
  if (app) await app.close().catch(() => {});
  if (keep || !completed) {
    console.error(`kept performance workspace: ${workRoot}`);
  } else {
    await fsp.rm(workRoot, { recursive: true, force: true });
  }
}
