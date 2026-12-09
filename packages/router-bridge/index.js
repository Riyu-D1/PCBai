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

  let CapacityAutorouter;
  try {
    const mod = await import("@tscircuit/capacity-autorouter");
    CapacityAutorouter = mod.CapacityAutorouter || mod.default;
    if (!CapacityAutorouter) throw new Error("CapacityAutorouter export not found");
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
    // Translate pads into SimpleRouteJson. Power nets with many pads (GND)
    // are routed like any other net; the autorouter decides.
    const srj = {
      type: "simple_route_json",
      layerCount: 2,
      minTraceWidth: input.track_width_mm || 0.25,
      minViaDiameter: 0.6,
      boardOutline: [
        { x: 0, y: 0 },
        { x: input.board.width, y: 0 },
        { x: input.board.width, y: input.board.height },
        { x: 0, y: input.board.height },
      ],
      obstacles: [],
      connections: [],
    };

    const byNet = new Map();
    for (const pad of input.pads || []) {
      if (!pad.net) continue;
      if (!byNet.has(pad.net)) byNet.set(pad.net, []);
      byNet.get(pad.net).push(pad);
    }

    for (const [net, pads] of byNet.entries()) {
      if (pads.length < 2) continue;
      srj.connections.push({
        name: net,
        pointsToConnect: pads.map((p) => ({
          x: p.x,
          y: p.y,
          layer: p.layer === "bottom" ? "bottom" : "top",
          pointId: p.id,
        })),
      });
    }

    const autorouter = new CapacityAutorouter(srj, {
      capacityDepth: 50,
    });
    const solved = autorouter.solveSync ? autorouter.solveSync() : autorouter.solve();

    const traces = [];
    const routed = new Set();
    const output = solved && solved.traces ? solved.traces : (autorouter.solvedRoutes || []);
    for (const trace of autorouter.getSolvedRoutes ? autorouter.getSolvedRoutes() : output) {
      if (!trace) continue;
      const net = (trace.connection && trace.connection.name) || trace.connectionName || "";
      if (net) routed.add(net);
      for (const wire of trace.route || trace.wires || []) {
        if (!wire.layer) continue;
        traces.push({
          net,
          layer: String(wire.layer).includes("bottom") ? "B.Cu" : "F.Cu",
          width: wire.width || input.track_width_mm || 0.25,
          points: (wire.points || []).map((pt) => [pt.x, pt.y]),
        });
      }
    }

    const unrouted = netNames.filter((n) => byNet.has(n) && byNet.get(n).length > 1 && !routed.has(n));
    answer({
      ok: unrouted.length === 0,
      message: unrouted.length === 0 ? "all nets routed" : `${unrouted.length} nets left unrouted`,
      routed_nets: [...routed],
      unrouted_nets: unrouted,
      traces,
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
