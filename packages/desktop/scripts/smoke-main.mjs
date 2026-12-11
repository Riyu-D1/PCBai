import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const desktopDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
for (const file of ["main.cjs", "preload.cjs", "package.json"]) {
  if (!fs.existsSync(path.join(desktopDir, file))) throw new Error(`${file} missing`);
}
const pkg = JSON.parse(fs.readFileSync(path.join(desktopDir, "package.json"), "utf8"));
for (const target of ["dmg", "nsis", "AppImage", "deb"]) {
  const serialized = JSON.stringify(pkg.build);
  if (!serialized.includes(target)) throw new Error(`electron-builder target ${target} missing`);
}
console.log("desktop package metadata smoke check passed");
