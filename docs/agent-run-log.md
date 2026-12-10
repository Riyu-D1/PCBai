# Agent run log

This file records real separate-agent evaluations of the shipped skills plus MCP server. It is evidence, not a product claim.

## Run 1 — 2026-12-10, separate Devin session

- Session: https://app.devin.ai/sessions/adc78de55cdc402ca9effbeea89fd02c
- Branch/commit: `devin/run2-a6-viewer-interactions` / `a080734a970cb8e4208ff6e1936a692235ceb3d3`
- Project copy: `/tmp/pcbai-eval/fast-test` (child-session temporary copy; archive was attached to that session)
- Task verbatim: **add an I2C sensor header with pull-ups and re-run the gate**
- Result: **not clean**

### Outcome

The agent added `J2` (`Conn_01x04`, pins `3V3`/`GND`/`SDA`/`SCL`, DNP) and pull-ups `R4`/`R5` (4.7 kΩ 0603, `C23162`, Basic). Schematic generation, placement, BOM fit, ERC, parity, and manual MCP routing reached 0 ERC errors, 0 parity errors, 0 unrouted items, and 0 non-zone DRC errors. The gate still ended `blocked` with 112 DRC blockers because all 112 were stale `GND.F.Cu.1` zone-fill clearance violations and MCP had no zone-refill operation. Autorouting was unavailable because Node/router-bridge dependencies and Freerouting were absent; `pcbnew` was also unavailable inside the child venv.

| check | result | evidence |
|---|---:|---|
| `check_run` | 0 errors / 4 warnings | MCP final validation |
| `erc_run` | 0 errors / 0 warnings | `/tmp/pcbai-eval/fast-test/build/pcbai/reports/erc.json` |
| `drc_run` | 112 errors / 18 warnings; 0 non-zone errors | `/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json` |
| `bom_fit` | 9 lines, 8 fitted, 1 DNP, 0 unfitted | `snapshot-sqlite` snapshot 2026-12-10 |
| `gate_run`/`gate_status` | `blocked`, 112 blockers | `/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json` |
| routing | 66 segments, 7 vias, 0 unrouted items | gate report |

### Journal summary

Journal: `/tmp/pcbai-eval/fast-test/.pcbai/journal.jsonl`, 346 entries. Counts by type: `generate_project`=1, `route_net`=2, `rotate_footprint`=2, `add_track`=191, `add_via`=15, `undo`=135.

The first mutation was `generate_project` `cmd-44172c349ea5`. Two `route_net` entries followed from failed/unavailable autorouting paths. The manual routing portion used `rotate_footprint`, `add_track`, and `add_via`; many entries were later undone while the agent iteratively fixed geometry. This is exactly the kind of noisy journal a higher-level routing or batching tool should avoid.

### Exact ordered MCP tool calls

Compact arguments/key results are copied from the child-attached machine-readable `run-log.json`. Large specs are elided by the child as `<spec: ...>`; no result was invented here.

| # | tool | compact arguments | status | key result fields |
|---:|---|---|---|---|
| 1 | `project_open` | `{"path":"/tmp/pcbai-eval/fast-test"}` | ok=True / isError=False | `{"kicad_version":20250114,"name":"fast-test"}` |
| 2 | `project_status` | `{}` | ok=True / isError=False | `{"components":9,"gate_status":null,"journal_len":0,"nets":12,"placements":9}` |
| 3 | `check_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"warnings":4}` |
| 4 | `gate_status` | `{}` | ok=False / isError=False | `{"error":{"code":"not_found","details":{},"message":"gate report does not exist: /tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json"}}` |
| 5 | `erc_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/erc.json","warnings":0}` |
| 6 | `drc_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json","warnings":12}` |
| 7 | `plan_read` | `{}` | ok=True / isError=False | `{"chars":0,"exists":false,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 8 | `design_graph` | `{"include":["components","nets","placements"]}` | ok=True / isError=False | `{"components":9,"nets":12,"placements":9}` |
| 9 | `bom_fit` | `{"download_parts":false}` | ok=True / isError=False | `{"provider_error":"no dated parts snapshot is cached; run `pcbai parts update` first or allow the first-run download","total":7,"unfitted":7}` |
| 10 | `bom_fit` | `{}` | ok=True / isError=False | `{"provider_error":null,"total":7,"unfitted":0}` |
| 11 | `plan_update` | `{"actor":"manager","append":false,"content":"Add an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to fast-test and re-run the pre-order gate through MCP.","section":"Goal"}` | ok=True / isError=False | `{"chars":144,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 12 | `plan_read` | `{}` | ok=True / isError=False | `{"chars":144,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 13 | `spec_validate` | `{"spec":"<spec: 5 blocks, 5 connections>"}` | ok=True / isError=False | `{"blocks":5,"errors":[],"ok":true,"spec_version":1}` |
| 14 | `spec_expand` | `{"spec":"<spec: 5 blocks, 5 connections>"}` | ok=True / isError=False | `{"components":12,"nets":10,"parts_fit":0,"warnings":["parts fit unavailable: no explicit environment parts provider configured; project configuration or the default snapshot cache may still provide one"]}` |
| 15 | `parts_get` | `{"lcsc":"C23162"}` | ok=True / isError=False | `{"lcsc":"C23162","library_type":"Basic","mpn":"0603WAF4701T5E","provider":"snapshot-sqlite","snapshot_date":"2026-12-10","stock":19139751}` |
| 16 | `plan_update` | `{"actor":"manager","append":false,"content":"- Work only on temporary copy /tmp/pcbai-eval/fast-test.\n- Use PCBai MCP tools for facts and mutations; no hand-editing KiCad S-expressions.\n- Do not contact JLCPCB or pa...` | ok=True / isError=False | `{"chars":441,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 17 | `plan_update` | `{"actor":"manager","append":false,"content":"- Baseline fast-test: 9 components, 12 nets, 9 placements, 0 journal entries.\n- Baseline check_run: 0 errors, 4 warnings (all review_single_pin_net on J1.SBU1/SBU2, U1.IO4...` | ok=True / isError=False | `{"chars":894,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 18 | `plan_update` | `{"actor":"manager","append":false,"content":"1. [hardware] Design I2C sensor header (3V3, GND, SDA, SCL) + 4.7k pull-ups using shipped blocks i2c_pullups and header_gpio, verify parts via MCP.\n2. [coder] Apply spec v...` | ok=True / isError=False | `{"chars":1269,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 19 | `generate` | `{"out_dir":"/tmp/pcbai-eval/fast-test","overwrite":true,"route":true,"spec":"<spec: 5 blocks, 5 connections>"}` | ok=True / isError=False | `{"files":16,"journal_cmd_id":"cmd-44172c349ea5","router_ok":false,"unrouted_nets":10,"warnings":["router unavailable: node is not installed; board left as unrouted ratsnest; freerouting fallback: router unavailable: freerouting executable not found on PATH;...` |
| 20 | `project_status` | `{}` | ok=True / isError=False | `{"components":12,"gate_status":null,"journal_len":1,"nets":14,"placements":12}` |
| 21 | `check_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"warnings":4}` |
| 22 | `erc_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/erc.json","warnings":0}` |
| 23 | `drc_run` | `{}` | ok=True / isError=False | `{"errors":68,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json","warnings":18}` |
| 24 | `project_open` | `{"path":"/tmp/pcbai-eval/fast-test"}` | ok=False / isError=True | `{"exception":"ImportError(\"cannot import name 'AttrsInstance' from 'attr' (/usr/lib/python3/dist-packages/attr/__init__.py)\")"}` |
| 25 | `route_run` | `{"router":"auto"}` | ok=False / isError=True | `{"exception":"ImportError(\"cannot import name 'AttrsInstance' from 'attr' (/usr/lib/python3/dist-packages/attr/__init__.py)\")"}` |
| 26 | `project_open` | `{"path":"/tmp/pcbai-eval/fast-test"}` | ok=True / isError=False | `{"kicad_version":20250114,"name":"fast-test"}` |
| 27 | `route_run` | `{"router":"auto"}` | ok=True / isError=False | `{"data_ok":false,"journal_cmd_id":"cmd-2afb7b0e6ad9","router":"tscircuit","segments_and_vias":0,"unrouted_nets":10,"zones_refilled":true}` |
| 28 | `drc_run` | `{}` | ok=True / isError=False | `{"errors":38,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json","warnings":16}` |
| 29 | `bom_fit` | `{}` | ok=True / isError=False | `{"provider_error":null,"total":9,"unfitted":0}` |
| 30 | `gate_run` | `{"boards":5,"margin":0.2}` | ok=True / isError=False | `{"blocking":38,"drc_errors":38,"erc_errors":0,"report_file":"/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json","status":"blocked"}` |
| 31 | `gate_status` | `{}` | ok=True / isError=False | `{"blocking":38,"report_file":"/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json","signoff_valid":false,"status":"blocked"}` |
| 32 | `design_graph` | `{"include":["nets","placements"]}` | ok=True / isError=False | `{"components":0,"nets":14,"placements":12}` |
| 33 | `render` | `{"target":"pcb-top","width":1200}` | ok=False / isError=False | `{"error":{"code":"invalid_arguments","details":{"target":"pcb-top"},"message":"target must be one of sch, pcb_top, pcb_bottom, pcb_3d"}}` |
| 34 | `render` | `{"target":"pcb_top","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":"/tmp/pcbai-eval/fast-test/build/pcbai/renders/fast-test-pcb_top.png","svg_path":null}` |
| 35 | `render` | `{"target":"sch","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":null,"svg_path":"/tmp/pcbai-eval/fast-test/build/pcbai/renders/schematic/fast-test.svg"}` |
| 36 | `commands_apply` | `{"actor":"coder","commands":[{"params":{"delta":180,"ref":"R4"},"type":"rotate_footprint"},{"params":{"delta":180,"ref":"R5"},"type":"rotate_footprint"}]}` | ok=True / isError=False | `{"applied":2,"first_id":"cmd-3aaa7d84e211","last_id":"cmd-421b3ed7f7d1"}` |
| 37 | `net_get` | `{"name":"i2c_hdr_SDA"}` | ok=True / isError=False | `{"name":"i2c_hdr_SDA","pins":[["R4","1",[26.055,16.85]],["J2","3",[30.73,16.35]]]}` |
| 38 | `net_get` | `{"name":"i2c_hdr_SCL"}` | ok=True / isError=False | `{"name":"i2c_hdr_SCL","pins":[["R5","1",[26.051,18.766]],["J2","4",[30.73,18.89]]]}` |
| 39 | `commands_apply` | `{"actor":"coder","command_types":{"add_track":61,"add_via":5},"commands_count":66}` | ok=True / isError=False | `{"applied":66,"first_id":"cmd-ca830a3f2d03","last_id":"cmd-d79598515d1b"}` |
| 40 | `drc_run` | `{}` | ok=True / isError=False | `{"errors":110,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json","warnings":18}` |
| 41 | `undo` | `{"actor":"coder","n":66}` | ok=True / isError=False | `{"first_id":"cmd-5beb5f324d08","last_id":"cmd-5f5f0ce11377","undone_count":66}` |
| 42 | `commands_apply` | `{"actor":"coder","command_types":{"add_track":64,"add_via":5},"commands_count":69}` | ok=True / isError=False | `{"applied":69,"first_id":"cmd-2b1c0e3fd325","last_id":"cmd-d1d52e9652da"}` |
| 43 | `check_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"warnings":4}` |
| 44 | `erc_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/erc.json","warnings":0}` |
| 45 | `drc_run` | `{}` | ok=True / isError=False | `{"errors":116,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json","warnings":18}` |
| 46 | `gate_run` | `{"boards":5,"margin":0.2}` | ok=True / isError=False | `{"blocking":116,"drc_errors":116,"erc_errors":0,"report_file":"/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json","status":"blocked"}` |
| 47 | `gate_status` | `{}` | ok=True / isError=False | `{"blocking":116,"report_file":"/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json","signoff_valid":false,"status":"blocked"}` |
| 48 | `render` | `{"target":"pcb_top","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":"/tmp/pcbai-eval/fast-test/build/pcbai/renders/fast-test-pcb_top.png","svg_path":null}` |
| 49 | `undo` | `{"actor":"coder","n":69}` | ok=True / isError=False | `{"first_id":"cmd-c9d879e24793","last_id":"cmd-d5459fa73c5f","undone_count":69}` |
| 50 | `commands_apply` | `{"actor":"coder","command_types":{"add_track":66,"add_via":5},"commands_count":71}` | ok=True / isError=False | `{"applied":71,"first_id":"cmd-0d8cfa31433f","last_id":"cmd-b0608e249bda"}` |
| 51 | `project_status` | `{}` | ok=True / isError=False | `{"components":12,"gate_status":"blocked","journal_len":346,"nets":14,"placements":12}` |
| 52 | `check_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"warnings":4}` |
| 53 | `erc_run` | `{}` | ok=True / isError=False | `{"errors":0,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/erc.json","warnings":0}` |
| 54 | `drc_run` | `{}` | ok=True / isError=False | `{"errors":112,"infos":0,"report":"/tmp/pcbai-eval/fast-test/build/pcbai/reports/drc.json","warnings":18}` |
| 55 | `bom_fit` | `{}` | ok=True / isError=False | `{"provider_error":null,"total":9,"unfitted":0}` |
| 56 | `gate_run` | `{"boards":5,"margin":0.2}` | ok=True / isError=False | `{"blocking":112,"drc_errors":112,"erc_errors":0,"report_file":"/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json","status":"blocked"}` |
| 57 | `gate_status` | `{}` | ok=True / isError=False | `{"blocking":112,"report_file":"/tmp/pcbai-eval/fast-test/build/pcbai/gate/gate-report.json","signoff_valid":false,"status":"blocked"}` |
| 58 | `render` | `{"target":"pcb_top","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":"/tmp/pcbai-eval/fast-test/build/pcbai/renders/fast-test-pcb_top.png","svg_path":null}` |
| 59 | `plan_update` | `{"actor":"manager","append":false,"content":"- Updated fast-test: 12 components (added J2 Conn_01x04 DNP, R4/R5 4.7k C23162), 14 nets, 12 placements, 346 journal entries.\n- check_run: 0 errors, 4 warnings (pre-existi...` | ok=True / isError=False | `{"chars":1512,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 60 | `plan_update` | `{"actor":"manager","append":false,"content":"- Used spec_validate -> spec_expand -> generate with shipped blocks i2c_pullups (4.7k, C23162) and header_gpio (3V3, GND, SDA, SCL) because commands_apply add_component is ...` | ok=True / isError=False | `{"chars":2147,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 61 | `plan_update` | `{"actor":"manager","append":false,"content":"1. Should packages/router-bridge dependencies (pnpm install) or freerouting be provisioned in the environment, or should PCBai add a refill_zones MCP tool/command so manual...` | ok=True / isError=False | `{"chars":2576,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |
| 62 | `plan_update` | `{"actor":"reviewer","append":true,"content":"Reviewer verdict: blocked \u2014 112 DRC blockers (all stale GND.F.Cu.1 zone-fill clearance after manual commands_apply routing; 0 ERC errors, 0 parity errors, 0 unrouted_i...` | ok=True / isError=False | `{"chars":2808,"exists":true,"path":"/tmp/pcbai-eval/fast-test/.pcbai/PLAN.md"}` |

### What confused the agent or required guessing

1. **No zone-refill MCP operation.** After manual `add_track`/`add_via` routing there was no way to refill `GND.F.Cu.1`; `route_run` was not a safe substitute because it replaces existing copper.
2. **`add_component` is schematic-only.** There is no netlist-sync or add-footprint-to-PCB MCP path, so the agent correctly avoided incremental schematic addition for a generated board and used spec regeneration instead.
3. **Autorouting setup was under-documented.** Node, `packages/router-bridge/node_modules`, Freerouting, and an importable `pcbnew` module were all absent in the clean child environment. The docs did not tell the agent how to provision them.
4. **`generate(overwrite=true)` destroys the previously routed board.** That behavior is logical for regeneration but was not prominent enough in tool descriptions; combined with missing autorouter dependencies it left 68 unconnected items.
5. **Documentation contradictions.** One MCP section still called routing/library import unsupported while other sections documented them as implemented. `journal`/`doctor` CLI commands were also easy to mistake for MCP tools; `journal_read` was missing from MCP.
6. **Environment mixing produced a bad error.** Putting `/usr/lib/python3/dist-packages` on the child venv `PYTHONPATH` made the MCP client fail with `ImportError: cannot import name AttrsInstance from attr`. The correct fix is a system-site-packages venv or explicit KiCad module path setup, not blindly extending `PYTHONPATH`.
7. **Manual routing is far too low-level.** The agent needed hundreds of journal entries and 135 undo entries while iterating track geometry. That is evidence that autorouter provisioning or a higher-level routing/batch command is necessary for a clean agent workflow.

### Fixes made from this log

- Added journaled, undoable `refill_zones` core command and MCP `refill_zones` tool.
- Added MCP `journal_read` so agents need not inspect `.pcbai/journal.jsonl` out-of-band.
- Corrected the stale routing/library-import contradiction in `docs/mcp-tools.md`.
- Documented router-bridge/Freerouting/`pcbnew` setup, the schematic-only nature of `add_component`, spec regeneration semantics, and the fact that `route_run` replaces copper.
- Updated agent instructions to use `journal_read` in MCP-only hosts and to prefer spec regeneration for generated-project block additions.

Run 2 is pending; this file is not yet evidence of a clean run.
