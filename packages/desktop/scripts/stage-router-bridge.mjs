import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const desktopDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(desktopDir, "..", "..");
const target = path.join(desktopDir, "router-bridge-staged");

// pnpm install lays node_modules out as symlinks into the workspace-root
// store, so copying packages/router-bridge verbatim ships dangling links and
// the packaged autorouter cannot resolve @tscircuit/capacity-autorouter.
// `pnpm deploy` rewrites the package into a self-contained directory whose
// internal symlinks stay inside the copied tree.
const lockfile = path.join(repoRoot, "pnpm-lock.yaml");
const fingerprint = createHash("sha256")
  .update(fs.readFileSync(lockfile))
  .update(fs.readFileSync(path.join(repoRoot, "packages", "router-bridge", "package.json")))
  .digest("hex");
const marker = path.join(target, ".pcbai-staged");
if (
  fs.existsSync(path.join(target, "node_modules", "@tscircuit", "capacity-autorouter")) &&
  fs.existsSync(marker) &&
  fs.readFileSync(marker, "utf8") === fingerprint
) {
  console.log(`staged router bridge is up to date at ${target}`);
} else {
  fs.rmSync(target, { recursive: true, force: true });
  // pnpm 10 refuses non-injected workspace deploys without --legacy; pnpm 9
  // does not know the flag. Detect once and pass it only when understood.
  const shellOpt = { shell: process.platform === "win32" };
  const pnpmVersion = execFileSync("pnpm", ["--version"], { encoding: "utf8", ...shellOpt }).trim();
  const legacyFlag = Number(pnpmVersion.split(".")[0]) >= 10 ? ["--legacy"] : [];
  execFileSync("pnpm", ["--filter", "pcbai-router-bridge", "deploy", "--prod", ...legacyFlag, target], {
    cwd: repoRoot,
    stdio: "inherit",
    ...shellOpt,
  });
  fs.writeFileSync(marker, fingerprint);
  console.log(`staged self-contained router bridge at ${target}`);
}

if (!fs.existsSync(path.join(target, "node_modules", "@tscircuit", "capacity-autorouter"))) {
  throw new Error(`staged router bridge is missing @tscircuit/capacity-autorouter under ${target}`);
}
