#!/usr/bin/env node
/**
 * pcbai router bridge.
 *
 * Reads one JSON document on stdin:
 *   { board: {width, height}, pads: [{id, net, x, y, width, height, type, layer}],
 *     nets: [name], clearance_mm, track_width_mm }
 * Writes one JSON document on stdout:
 *   { ok, degraded?, message, routed_nets, unrouted_nets, traces: [{net, points:[[x,y]..], layer, width}] }
 *
 * Graceful degradation: if @tscircuit/capacity-autorouter is not installed or
 * fails to load, the bridge still answers valid JSON with degraded:true and
 * every net in unrouted_nets. pcbai treats that as "ratsnest left in place",
 * never as a failure to hide.
 */

function answer(obj) {
  process.stdout.write(JSON.stringify(obj) + "\n");
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8");
}

async function main() {
  const raw = await readStdin();
  let input;
  try {
    input = JSON.parse(raw);
  } catch (err) {
    answer({ ok: false, degraded: true, message: `invalid JSON input: ${err.message}`, routed_nets: [], unrouted_nets: [] });
    return;
  }
  const netNames = input.nets || [];

  let AutoroutingPipelineSolver;
  try {
    const mod = await import("@tscircuit/capacity-autorouter");
    AutoroutingPipelineSolver = mod.AutoroutingPipelineSolver;
    if (!AutoroutingPipelineSolver) throw new Error("AutoroutingPipelineSolver export not found");
  } catch (err) {
    answer({
      ok: false,
      degraded: true,
      message: `@tscircuit/capacity-autorouter unavailable (${err.message}); run 'pnpm install' in packages/router-bridge`,
      routed_nets: [],
      unrouted_nets: netNames,
    });
    return;
  }

  try {
    const clearance = input.clearance_mm || 0.15;
    const holeClearance = input.hole_clearance_mm || clearance;
    const trackWidth = input.track_width_mm || 0.25;
    const srj = {
      layerCount: 2,
      minTraceWidth: trackWidth,
      nominalTraceWidth: trackWidth,
      minViaHoleDiameter: 0.3,
      minViaPadDiameter: 0.6,
      defaultObstacleMargin: clearance,
      minTraceToPadEdgeClearance: clearance,
      minTraceToHoleEdgeClearance: holeClearance,
      minBoardEdgeClearance: clearance,
      minViaEdgeToPadEdgeClearance: clearance,
      minViaHoleEdgeToViaHoleEdgeClearance: clearance,
      minPlatedHoleDrillEdgeToDrillEdgeClearance: clearance,
      minPadEdgeToPadEdgeClearance: clearance,
      obstacles: [],
      bounds: { minX: 0, maxX: input.board.width, minY: 0, maxY: input.board.height },
      connections: [],
    };

    const byNet = new Map();
    for (const pad of input.pads || []) {
      if (!pad.net) continue;
      if (!byNet.has(pad.net)) byNet.set(pad.net, []);
      byNet.get(pad.net).push(pad);
    }

    for (const pad of input.pads || []) {
      const layers = pad.type === "th" ? ["top", "bottom"] : [pad.layer === "bottom" ? "bottom" : "top"];
      srj.obstacles.push({
        type: "rect",
        layers,
        center: { x: pad.x, y: pad.y },
        width: pad.width || 1,
        height: pad.height || 1,
        connectedTo: pad.net ? [pad.net] : [],
      });
    }

    for (const keepout of input.keepouts || []) {
      const layers = (keepout.layers || []).map((layer) => layer === "B.Cu" ? "bottom" : "top");
      if (!layers.length) continue;
      srj.obstacles.push({
        type: "rect",
        layers,
        center: { x: keepout.x, y: keepout.y },
        width: keepout.width || 1,
        height: keepout.height || 1,
        ccwRotationDegrees: keepout.rotation || 0,
        connectedTo: [],
      });
    }

    for (const [net, pads] of byNet.entries()) {
      if (pads.length < 2) continue;
      srj.connections.push({
        name: net,
        pointsToConnect: pads.map((p) => (
          p.type === "th"
            ? { x: p.x, y: p.y, layers: ["top", "bottom"] }
            : { x: p.x, y: p.y, layer: p.layer === "bottom" ? "bottom" : "top" }
        )),
      });
    }

    const solver = new AutoroutingPipelineSolver(srj);
    let steps = 0;
    const maxSteps = input.max_steps || 200000;
    while (!solver.solved && !solver.failed && steps < maxSteps) {
      solver.step();
      steps += 1;
    }
    if (solver.failed) throw new Error(solver.error || "autorouter failed");
    if (!solver.solved) throw new Error(`autorouter did not finish within ${maxSteps} steps`);

    const solved = solver.getOutputSimpleRouteJson();
    const traces = [];
    const vias = [];
    const routed = new Set();
    for (const trace of solved.traces || []) {
      const net = trace.connection_name || trace.connectionName || "";
      if (net) routed.add(net);
      let current = [];
      let currentLayer = null;
      let width = input.track_width_mm || 0.25;
      const flush = () => {
        if (current.length >= 2) {
          traces.push({
            net,
            layer: currentLayer === "bottom" ? "B.Cu" : "F.Cu",
            width_mm: width,
            points: current,
          });
        }
        current = [];
      };
      for (const item of trace.route || []) {
        if (item.route_type === "wire") {
          const layer = item.layer === "bottom" ? "bottom" : "top";
          if (currentLayer !== null && layer !== currentLayer) flush();
          currentLayer = layer;
          width = Math.max(item.width || width, trackWidth);
          current.push([item.x, item.y]);
        } else if (item.route_type === "via") {
          flush();
          vias.push({
            net,
            x: item.x,
            y: item.y,
            drill: item.via_hole_diameter || input.via_hole_diameter || 0.3,
            size: item.via_diameter || input.via_pad_diameter || 0.6,
          });
          currentLayer = item.to_layer === "bottom" ? "bottom" : "top";
        }
      }
      flush();
    }

    const unrouted = netNames.filter((n) => byNet.has(n) && byNet.get(n).length > 1 && !routed.has(n));
    answer({
      ok: unrouted.length === 0,
      message: unrouted.length === 0 ? `all nets routed in ${steps} solver steps` : `${unrouted.length} nets left unrouted`,
      routed_nets: [...routed],
      unrouted_nets: unrouted,
      traces,
      vias,
    });
  } catch (err) {
    answer({
      ok: false,
      degraded: true,
      message: `autorouter failed: ${err.message}`,
      routed_nets: [],
      unrouted_nets: netNames,
    });
  }
}

main().catch((err) => {
  answer({ ok: false, degraded: true, message: `bridge crash: ${err.message}`, routed_nets: [], unrouted_nets: [] });
});
