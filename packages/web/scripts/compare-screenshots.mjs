#!/usr/bin/env node
// Pixel-compare freshly captured product screenshots with the committed evidence.
// Uses Chromium's PNG decoder/canvas instead of adding a native image dependency.

import { readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const baselineDir = process.env.PCBAI_SCREENSHOT_BASELINE || path.join(repo, "docs/screenshots");
const currentDir = process.env.PCBAI_SCREENSHOT_DIR || "/tmp/pcbai-screenshots";
const reportPath = process.env.PCBAI_SCREENSHOT_DIFF_REPORT || "/tmp/pcbai-screenshot-diff.json";
const maxRatio = Number(process.env.PCBAI_SCREENSHOT_TOLERANCE || "0.02");
const channelDelta = Number(process.env.PCBAI_SCREENSHOT_CHANNEL_DELTA || "16");

async function main() {
  const baselineNames = (await readdir(baselineDir)).filter((name) => /^web-(light|dark)-.+\.png$/.test(name)).sort();
  const currentNames = (await readdir(currentDir)).filter((name) => /^web-(light|dark)-.+\.png$/.test(name)).sort();
  const missing = baselineNames.filter((name) => !currentNames.includes(name));
  const unexpected = currentNames.filter((name) => !baselineNames.includes(name));
  if (missing.length || unexpected.length) {
    throw new Error(`screenshot set mismatch; missing=${missing.join(",") || "none"} unexpected=${unexpected.join(",") || "none"}`);
  }

  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  const rows = [];
  try {
    for (const name of baselineNames) {
      const before = await readFile(path.join(baselineDir, name), "base64");
      const after = await readFile(path.join(currentDir, name), "base64");
      const result = await page.evaluate(async ({ beforeData, afterData, deltaLimit }) => {
        async function pixels(data) {
          const image = new Image();
          image.src = `data:image/png;base64,${data}`;
          await image.decode();
          const canvas = document.createElement("canvas");
          canvas.width = image.naturalWidth;
          canvas.height = image.naturalHeight;
          const context = canvas.getContext("2d", { willReadFrequently: true });
          context.drawImage(image, 0, 0);
          return { width: canvas.width, height: canvas.height, pixels: context.getImageData(0, 0, canvas.width, canvas.height).data };
        }
        const a = await pixels(beforeData);
        const b = await pixels(afterData);
        if (a.width !== b.width || a.height !== b.height) {
          return { width: [a.width, b.width], height: [a.height, b.height], sizeMismatch: true, diffRatio: 1, differentPixels: a.width * a.height };
        }
        let different = 0;
        for (let index = 0; index < a.pixels.length; index += 4) {
          const delta = Math.max(
            Math.abs(a.pixels[index] - b.pixels[index]),
            Math.abs(a.pixels[index + 1] - b.pixels[index + 1]),
            Math.abs(a.pixels[index + 2] - b.pixels[index + 2]),
          );
          if (delta > deltaLimit) different += 1;
        }
        const total = a.width * a.height;
        return { width: a.width, height: a.height, sizeMismatch: false, diffRatio: different / total, differentPixels: different, totalPixels: total };
      }, { beforeData: before, afterData: after, deltaLimit: channelDelta });
      rows.push({ name, ...result, tolerance: maxRatio, ok: !result.sizeMismatch && result.diffRatio <= maxRatio });
      console.log(`${name}: ${(result.diffRatio * 100).toFixed(3)}% different`);
    }
  } finally {
    await browser.close();
  }
  const failures = rows.filter((row) => !row.ok);
  await writeFile(reportPath, JSON.stringify({ tolerance: maxRatio, channelDelta, count: rows.length, failures, rows }, null, 2), "utf8");
  if (failures.length) {
    throw new Error(`screenshot diff failed for ${failures.map((row) => row.name).join(", ")}; report: ${reportPath}`);
  }
  console.log(`screenshot diff passed for ${rows.length} images (tolerance ${(maxRatio * 100).toFixed(1)}%)`);
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
