// Self-test for the router bridge: feeds a tiny two-pad board and checks the
// response is valid JSON with the required shape. Passes in degraded mode too
// (when the autorouter dependency is not installed) — the contract is the
// protocol, not the routing outcome.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const input = {
  board: { width: 30, height: 20 },
  nets: ["GND", "+5V"],
  pads: [
    { id: "J1.A4", net: "+5V", x: 5, y: 5, width: 1, height: 1, type: "smd", layer: "top" },
    { id: "U1.3", net: "+5V", x: 20, y: 15, width: 1, height: 1, type: "smd", layer: "top" },
    { id: "J1.A1", net: "GND", x: 5, y: 8, width: 1, height: 1, type: "smd", layer: "top" },
    { id: "U1.1", net: "GND", x: 18, y: 15, width: 1, height: 1, type: "smd", layer: "top" },
  ],
  clearance_mm: 0.15,
  track_width_mm: 0.25,
};

const out = execFileSync("node", [join(here, "..", "index.js")], {
  input: JSON.stringify(input),
  encoding: "utf8",
});
const result = JSON.parse(out.trim());
const required = ["ok", "message", "routed_nets", "unrouted_nets"];
for (const key of required) {
  if (!(key in result)) {
    console.error(`missing key ${key} in bridge output`);
    process.exit(1);
  }
}
console.log(`bridge answered: ok=${result.ok} degraded=${!!result.degraded} routed=${result.routed_nets.length} unrouted=${result.unrouted_nets.length}`);
console.log("selftest passed");
