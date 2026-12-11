#!/usr/bin/env node
/* Smoke one or more installed/copied PCBai desktop executables in the real OS shell. */

import { _electron as electron } from '@playwright/test';
import assert from 'node:assert/strict';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const desktopDir = path.resolve(scriptDir, '..');
const executables = process.argv.slice(2);
if (executables.length === 0) {
  console.error('usage: node scripts/smoke-installed.mjs <executable> [more executables...]');
  process.exit(2);
}

async function smokeExecutable(executable) {
  const resolved = path.resolve(executable);
  await fsp.access(resolved);
  const homeDir = await fsp.mkdtemp(path.join(os.tmpdir(), 'pcbai-installed-smoke-home-'));
  let app;
  try {
    app = await electron.launch({
      executablePath: resolved,
      args: [`--user-data-dir=${path.join(homeDir, 'electron-profile')}`],
      cwd: desktopDir,
      env: {
        ...process.env,
        HOME: homeDir,
        USERPROFILE: homeDir,
        APPDATA: path.join(homeDir, 'AppData', 'Roaming'),
        LOCALAPPDATA: path.join(homeDir, 'AppData', 'Local'),
        XDG_CONFIG_HOME: path.join(homeDir, '.config'),
        XDG_CACHE_HOME: path.join(homeDir, '.cache'),
      },
      timeout: 30000,
    });
    const page = await app.firstWindow();
    await page.waitForLoadState('domcontentloaded');
    await page.getByRole('heading', { name: 'New board' }).waitFor({ timeout: 15000 });
    const projectParent = path.join(homeDir, 'smoke-projects');
    const projectPath = path.join(projectParent, 'installed-smoke');
    await fsp.mkdir(projectParent, { recursive: true });
    const result = await page.evaluate(async ({ projectPath }) => {
      const bridge = window.pcbaiDesktop;
      if (!bridge?.apiBase || !bridge?.token) return { ok: false, error: 'desktop bridge missing' };
      const headers = { Authorization: `Bearer ${bridge.token}` };
      const healthResponse = await fetch(`${bridge.apiBase}/health`, { headers });
      const health = await healthResponse.json();
      const createUrl = new URL(`${bridge.apiBase}/projects`);
      createUrl.search = new URLSearchParams({ path: projectPath, name: 'installed-smoke' }).toString();
      const createResponse = await fetch(createUrl, { method: 'POST', headers });
      const createdBody = await createResponse.json();
      const created = createdBody?.data;
      const graphResponse = await fetch(`${bridge.apiBase}/projects/${encodeURIComponent(created?.id || '')}/graph`, { headers });
      return {
        ok: healthResponse.ok && createResponse.ok && graphResponse.ok,
        healthStatus: healthResponse.status,
        createStatus: createResponse.status,
        graphStatus: graphResponse.status,
        service: health?.data?.service,
        created,
        bridge: true,
      };
    }, { projectPath });
    assert.equal(result.bridge, true, 'desktop bridge missing');
    assert.equal(result.healthStatus, 200, `health returned HTTP ${result.healthStatus}`);
    assert.equal(result.service, 'pcbai-api');
    assert.equal(result.createStatus, 200, `project create returned HTTP ${result.createStatus}`);
    assert.equal(result.graphStatus, 200, `project graph returned HTTP ${result.graphStatus}`);
    assert.equal(result.created?.name, 'installed-smoke');
    await fsp.access(path.join(projectPath, 'installed-smoke.kicad_pro'));
    await fsp.access(path.join(projectPath, 'installed-smoke.kicad_sch'));
    await fsp.access(path.join(projectPath, 'installed-smoke.kicad_pcb'));

    await page.locator('#project-path').fill(projectPath);
    await page.getByRole('button', { name: 'Open' }).click();
    await page.getByRole('link', { name: 'installed-smoke' }).first().click();
    await page.waitForURL(/\/overview/, { timeout: 15000 });
    await page.getByTestId('graph-stats').waitFor({ state: 'visible', timeout: 15000 });
    console.log(`installed smoke passed: ${resolved}`);
  } finally {
    if (app) await app.close().catch(() => {});
    await fsp.rm(homeDir, { recursive: true, force: true }).catch(() => {});
  }
}

for (const executable of executables) {
  await smokeExecutable(executable);
}
