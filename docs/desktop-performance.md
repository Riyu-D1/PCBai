# Desktop performance evidence

Date: 2026-12-11  
Scope: desktop responsiveness with a synthetic 4-layer KiCad board containing 520 placed components.

This is a software responsiveness benchmark only. The fixture is deterministic and contains copper geometry, but it is not a meaningful routed circuit, not a hardware design, and not evidence of manufacturability, electrical correctness, or fab acceptance.

## Method

`scripts/build-large-fixture.py` creates a KiCad project with:

- 520 placed footprints (130 each of resistors, capacitors, LEDs, and SOIC-8 packages)
- four copper layers verified through `pcbnew`: `F.Cu`, `In1.Cu`, `In2.Cu`, `B.Cu`
- 1,040 deterministic copper track segments distributed across all four copper layers
- a `.kicad_pcb` file of roughly 2.2 MB
- metadata explicitly labelled as a synthetic benchmark fixture

`packages/desktop/scripts/perf-500-board.mjs` then launches the real Electron app, opens the project through the home screen, and measures real user-level transitions. Schematic/PCB workspace timings wait for KiCanvas's actual `kicanvas:load` completion signal, not merely for the React route to mount. The frame samples are `requestAnimationFrame` deltas measured after the loaded board is visible.

Run it with:

```bash
pnpm --filter @pcbai/web build
PCBAI_DESKTOP_PERF_EVIDENCE=/tmp/pcbai-desktop-perf xvfb-run -a pnpm --filter @pcbai/desktop perf:500
```

The evidence directory receives `perf500-board.png` and `perf500-summary.json`.

## Measured result

Environment: Linux x86_64, 8 CPU threads, 31 GB RAM, KiCad 10.0.8, Electron 33.4.11, xvfb with software WebGL/SwiftShader, no hardware GPU attached.

| Measurement | Result |
|---|---:|
| Fixture generation and pcbnew verification | 18,395 ms |
| Open project from desktop home | 121 ms |
| Project overview until graph/check cards render | 3,892 ms |
| Schematic workspace until KiCanvas load completes | 877 ms |
| PCB workspace until KiCanvas load completes | 2,857 ms |
| Schematic → PCB workspace round trip, both reloaded | 4,850 ms |
| Main-thread frame median/p95/max after board load | 16.7/16.7/16.7 ms |
| Main-thread frame median/p95/max during first 2 s of PCB load | 16.7/16.8/616.7 ms |
| Direct design-graph API fetch in renderer | 595 ms |

Post-load frame deltas are consistent with an unblocked 60 Hz compositor in this xvfb environment. The initial PCB load did produce one 616.7 ms software-rendering frame even though its median/p95 stayed at 16.7/16.8 ms; treat that as a measured initial-load jank, not proof of perfectly smooth rendering. These are not GPU rendering benchmarks. Hardware-GPU, macOS, and Windows performance remain unverified until the cross-platform desktop runners can execute.

![520-component four-layer benchmark board in the desktop PCB workspace](screenshots/perf500-board.png)
