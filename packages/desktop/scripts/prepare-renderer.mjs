import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const desktopDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(desktopDir, "..", "..");
const source = path.join(repoRoot, "packages", "web", "dist");
const target = path.join(desktopDir, "renderer");

if (!fs.existsSync(path.join(source, "index.html"))) {
  throw new Error("packages/web/dist/index.html is missing; run pnpm --filter @pcbai/web build first");
}

fs.rmSync(target, { recursive: true, force: true });
fs.cpSync(source, target, { recursive: true });

const indexPath = path.join(target, "index.html");
const index = fs.readFileSync(indexPath, "utf8")
  .replaceAll('src="/assets/', 'src="./assets/')
  .replaceAll('href="/assets/', 'href="./assets/');
fs.writeFileSync(indexPath, index, "utf8");

const sidecarDir = path.join(desktopDir, "sidecar");
const executable = process.platform === "win32" ? "pcbai-api.exe" : "pcbai-api";
if (!fs.existsSync(path.join(sidecarDir, executable))) {
  console.warn(`warning: ${path.join(sidecarDir, executable)} is missing; build the PyInstaller sidecar before packaging`);
}

execFileSync(process.execPath, [path.join(desktopDir, "scripts", "stage-router-bridge.mjs")], { stdio: "inherit" });

console.log(`prepared desktop renderer from ${source}`);
