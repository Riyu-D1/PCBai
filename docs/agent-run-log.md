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


## Run 2 — 2026-12-10, separate Devin session

- Session: https://app.devin.ai/sessions/9d6347aca5f7475baa791c06494bdd32
- Branch/commit: `devin/run2-a7-agent-surface` / `c0011d8311005b2231fb5859a7235cb0649f8855`
- Project copy: `/tmp/pcbai-eval-project/fast-test` (child-session temporary copy; archive `fast-test-i2c-modified.tar.gz` was attached to that session)
- Task verbatim: **add an I2C sensor header with pull-ups and re-run the gate**
- Result: **clean**

### Outcome

The agent added `J2` (`Conn_01x04`, pins `3V3`/`GND`/`SDA`/`SCL`, DNP by default) and pull-ups `R4`/`R5` (4.7 kΩ, `C23162`, Basic). It followed the generated-project rule: edited the spec, validated/expanded it, regenerated with overwrite, and routed with the provisioned tscircuit bridge. The gate reached `ready_for_signoff` unsigned with zero blockers. No KiCad S-expression file was hand-edited and no MCP capability was bypassed.

| check | result | evidence |
|---|---:|---|
| ERC | 0 errors / 0 warnings / 0 infos | `/tmp/pcbai-eval-project/fast-test/build/pcbai/reports/erc.json` |
| DRC | 0 errors / 16 warnings / 0 infos | `/tmp/pcbai-eval-project/fast-test/build/pcbai/reports/drc.json` |
| parity | 0 errors / 0 warnings | gate report |
| routing | 146 segments, 14 vias, 0 unrouted items | gate report |
| BOM fit / gate parts | 9 total BOM lines including DNP, 0 unfitted; 8 gate BOM lines, 1 Extended; $8.862 qty 5 | parts cost (snapshot 2026-12-10); snapshot-sqlite; supplier price tiers captured at snapshot time |
| gate | `ready_for_signoff`, 0 blockers, unsigned | `/tmp/pcbai-eval-project/fast-test/build/pcbai/gate/gate-report.json` |

DRC warnings were 16 `net_conflict` parity names rather than fabrication violations: 12 pre-existing baseline naming warnings plus four for the new I2C pull-up nets. DFM had two small-annular-ring warnings on unnumbered NPTH mounting holes. These did not block the gate.

### Journal summary

`journal_read` reported exactly one mutation entry: `cmd-b6f9c2faec73`, type `generate_project`, actor `agent:mcp`, result `ok`, applied at `2026-12-10T11:06:49.086544Z`. Params were `overwrite=true`, `route=true`, and the updated five-block YAML spec. The inverse recorded the pre-mutation project snapshot. This is the desired high-level journal shape compared with run 1's hundreds of low-level track/undo entries.

### Exact ordered MCP tool calls

Large spec/report/journal payloads are elided in this Markdown table; the child session attached the machine-readable `pcbai-mcp-run-log.json` with complete payloads. The ordering, tool names, success flags, and compact arguments/results below are copied from that file.

| # | tool | compact arguments | status | key result fields |
|---:|---|---|---|---|
| 1 | `project_open` | `{"path":"/tmp/pcbai-eval-project/fast-test"}` | ok=True / isError=False | `{"kicad_version":20250114,"name":"fast-test","path":"/tmp/pcbai-eval-project/fast-test","pcb":"/tmp/pcbai-eval-project/fast-test/fast-test.kicad_pcb","plan":"<elided>","project_file":"/tmp/pcbai-eval-project/fast-test/fast-test.kicad_pro","schematic":"/tmp/pcbai-eval-project/fast-test/fast-test.k...` |
| 2 | `project_status` | `{}` | ok=True / isError=False | `{"components":9,"gate_report":null,"gate_status":null,"journal_len":0,"kicad_version":20250114,"name":"fast-test","nets":12,"path":"/tmp/pcbai-eval-project/fast-test","pcb":"/tmp/pcbai-eval-project/fast-test/fast-test.kicad_pcb","placements":9,"plan":"<elided>","project_file":"/tmp/pcbai-eval-pro...` |
| 3 | `check_run` | `{}` | ok=True / isError=False | `{"summary":{"errors":0,"findings":"<4 findings>","infos":0,"warnings":4}}` |
| 4 | `gate_status` | `{}` | ok=False / isError=True | `null` |
| 5 | `journal_read` | `{}` | ok=True / isError=False | `{"count":0,"entries":"<0 entries>"}` |
| 6 | `erc_run` | `{}` | ok=True / isError=False | `{"report":"<elided>","summary":{"errors":0,"findings":"<0 findings>","infos":0,"warnings":0}}` |
| 7 | `drc_run` | `{}` | ok=True / isError=False | `{"report":"<elided>","summary":{"errors":0,"findings":"<12 findings>","infos":0,"warnings":12}}` |
| 8 | `design_graph` | `{}` | ok=True / isError=False | `{"components":{"C1":{"dnp":false,"fields":{"Datasheet":"...","Description":"...","KiLib_Generator":"...","LCSC":"...","MPN":"...","PCBAI_BLOCK":"..."},"footprint":"pcbai:C_0603_1608Metric","in_bom":true,"in_pos":true,"lib_id":"pcbai:C","pcb_uuid":"e34cf4a4-6ad5-4f8f-81e5-6d69aca4f5da","ref":"C1",...` |
| 9 | `plan_read` | `{}` | ok=True / isError=False | `{"content":"","exists":false,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 10 | `plan_update` | `{"actor":"manager","append":false,"content":"Add an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate to ready_for_signoff.","section":"Goal"}` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 11 | `plan_update` | `{"actor":"manager","append":false,"content":"- Use PCBai MCP tools for all project facts and mutations; never hand-edit KiCad S-expression files.\n- Follow the generated-project rule: update spec, validate/expand, reg...` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 12 | `plan_update` | `{"actor":"manager","append":false,"content":"- Baseline project opened: 9 components, 12 nets, 9 placements, 0 journal entries.\n- Baseline check_run: 0 errors, 4 warnings (all review_single_pin_net on J1 SBU1/SBU2 an...` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 13 | `plan_update` | `{"actor":"manager","append":false,"content":"1. [hardware] Design and validate updated spec adding header_gpio (3V3, GND, SDA, SCL) and i2c_pullups (4.7k to +3V3).\n2. [coder] Regenerate project with updated spec (ove...` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 14 | `spec_validate` | `{"spec":"<spec: 5 blocks, 5 connections>"}` | ok=True / isError=False | `{"blocks":5,"errors":[],"ok":true,"spec_version":1}` |
| 15 | `spec_expand` | `{"spec":"<spec: 5 blocks, 5 connections>"}` | ok=True / isError=False | `{"components":[{"block":"usb","footprint":"USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal","lcsc":"C5184243","ref":"J1","value":"USB_C_Receptacle"},{"block":"usb","footprint":"R_0603_1608Metric","lcsc":"C23186","ref":"R1","value":"5.1k"},{"block":"usb","footprint":"R_0603_1608Metric","lc...` |
| 16 | `plan_update` | `{"actor":"hardware","append":true,"content":"- [hardware] Approved spec update adding header_gpio (id=i2c_sensor, pins=[3V3, GND, SDA, SCL], J2 Conn_01x04 DNP/hand-soldered) and i2c_pullups (id=i2c_pu, r_ohms=4.7k, R4...` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 17 | `generate` | `{"out_dir":"/tmp/pcbai-eval-project/fast-test","overwrite":true,"route":true,"spec":"<spec: 5 blocks, 5 connections>"}` | ok=True / isError=False | `{"files":"<16 files>","findings":"<0 findings>","journal_entry":{"applied_at":"2026-12-10T11:06:49.086544Z","command":{"actor":"agent:mcp","created_at":"2026-12-10T11:06:49.086532Z","id":"cmd-b6f9c2faec73","params":{"overwrite":"...","route":"...","spec_text":"..."},"type":"generate_project"},"me...` |
| 18 | `project_status` | `{}` | ok=True / isError=False | `{"components":12,"gate_report":null,"gate_status":null,"journal_len":1,"kicad_version":20250114,"name":"fast-test","nets":14,"path":"/tmp/pcbai-eval-project/fast-test","pcb":"/tmp/pcbai-eval-project/fast-test/fast-test.kicad_pcb","placements":12,"plan":"<elided>","project_file":"/tmp/pcbai-eval-p...` |
| 19 | `check_run` | `{}` | ok=True / isError=False | `{"summary":{"errors":0,"findings":"<4 findings>","infos":0,"warnings":4}}` |
| 20 | `erc_run` | `{}` | ok=True / isError=False | `{"report":"<elided>","summary":{"errors":0,"findings":"<0 findings>","infos":0,"warnings":0}}` |
| 21 | `drc_run` | `{}` | ok=True / isError=False | `{"report":"<elided>","summary":{"errors":0,"findings":"<16 findings>","infos":0,"warnings":16}}` |
| 22 | `component_get` | `{"ref":"J2"}` | ok=True / isError=False | `{"dnp":true,"fields":{"Datasheet":"","Description":"","KiLib_Generator":"connector/pin_header_socket","PCBAI_BLOCK":"i2c_sensor"},"footprint":"pcbai:PinHeader_1x04_P2.54mm_Vertical","in_bom":true,"in_pos":true,"lib_id":"pcbai:Conn_01x04_Pin","pcb_uuid":"a6fad75a-46d3-4d96-9dfa-430ba35fd98f","ref"...` |
| 23 | `component_get` | `{"ref":"R4"}` | ok=True / isError=False | `{"dnp":false,"fields":{"Datasheet":"","Description":"","KiLib_Generator":"SMD_2terminal_chip_molded","LCSC":"C23162","MPN":"0603WAF4701T5E","PCBAI_BLOCK":"i2c_pu"},"footprint":"pcbai:R_0603_1608Metric","in_bom":true,"in_pos":true,"lib_id":"pcbai:R","pcb_uuid":"dedd950b-653e-4f87-9a27-0aa067c4b718...` |
| 24 | `net_get` | `{"name":"i2c_pu_sda"}` | ok=True / isError=False | `{"name":"i2c_pu_sda","netclass":null,"pins":[{"component_ref":"J2","layer":"F.Cu","name":"Pin_3","net":"i2c_pu_sda","number":"3","pad_uuid":null,"position_mm":["...","..."]},{"component_ref":"R4","layer":"F.Cu","name":"","net":"i2c_pu_sda","number":"1","pad_uuid":null,"position_mm":["...","..."]}]}` |
| 25 | `net_get` | `{"name":"i2c_pu_scl"}` | ok=True / isError=False | `{"name":"i2c_pu_scl","netclass":null,"pins":[{"component_ref":"R5","layer":"F.Cu","name":"","net":"i2c_pu_scl","number":"1","pad_uuid":null,"position_mm":["...","..."]},{"component_ref":"J2","layer":"F.Cu","name":"Pin_4","net":"i2c_pu_scl","number":"4","pad_uuid":null,"position_mm":["...","..."]}]}` |
| 26 | `bom_fit` | `{}` | ok=True / isError=False | `{"lines":[{"designators":["...","..."],"fit":{"evidence":"<elided>","notes":"...","offset_mm":"...","package_match":"...","pin_count_match":"...","rotation_correction_deg":"...","status":"..."},"footprint":"pcbai:C_0603_1608Metric","lcsc":"C19702","part":{"category":"...","datasheet_url":"...","d...` |
| 27 | `gate_run` | `{"boards":5,"margin":0.2}` | ok=True / isError=False | `{"report":"<elided>","report_file":"/tmp/pcbai-eval-project/fast-test/build/pcbai/gate/gate-report.json"}` |
| 28 | `gate_status` | `{}` | ok=True / isError=False | `{"report":"<elided>","report_file":"/tmp/pcbai-eval-project/fast-test/build/pcbai/gate/gate-report.json","signoff_valid":false}` |
| 29 | `journal_read` | `{}` | ok=True / isError=False | `{"count":1,"entries":"<1 entries>"}` |
| 30 | `render` | `{"side":"top","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":"/tmp/pcbai-eval-project/fast-test/build/pcbai/renders/fast-test-pcb_top.png","svg_path":null}` |
| 31 | `render` | `{"side":"bottom","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":"/tmp/pcbai-eval-project/fast-test/build/pcbai/renders/fast-test-pcb_top.png","svg_path":null}` |
| 32 | `plan_update` | `{"actor":"manager","append":false,"content":"- Confirm J2 (Conn_01x04 2.54mm vertical header) should remain DNP/hand-soldered (default) rather than fab-assembled.\n- Confirm I2C pinout order [3V3, GND, SDA, SCL] and 4...` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 33 | `plan_update` | `{"actor":"reviewer","append":true,"content":"- [reviewer] Verdict: ready for human sign-off. Gate status is ready_for_signoff (0 blockers, 0 ERC errors/warnings, 0 DRC errors, 16 DRC net_conflict parity warnings, 0 pa...` | ok=True / isError=False | `{"content":"# PCBai plan\n\n## Goal\n\nAdd an I2C sensor header (3V3, GND, SDA, SCL) with 4.7k pull-ups to +3V3 on the copied fast-test board and re-run the pre-order gate t...","exists":true,"path":"/tmp/pcbai-eval-project/fast-test/.pcbai/PLAN.md"}` |
| 34 | `gate_status` | `{}` | ok=True / isError=False | `{"report":"<elided>","report_file":"/tmp/pcbai-eval-project/fast-test/build/pcbai/gate/gate-report.json","signoff_valid":false}` |
| 35 | `render` | `{"target":"pcb_bottom","width":1200}` | ok=True / isError=False | `{"exit_code":0,"png_path":"/tmp/pcbai-eval-project/fast-test/build/pcbai/renders/fast-test-pcb_bottom.png","svg_path":null}` |

### What still confused the clean-run agent

1. **No MCP-visible block catalog.** It had to inspect `blocks/*/block.yaml` to discover `header_gpio` and `i2c_pullups` types/ports.
2. **Stale `render` documentation and silent unknown arguments.** Docs said `side`; the real schema uses `target`. Passing `side` was ignored, so the bottom-render attempt overwrote the top render once before the agent corrected the call.
3. **Wrong gate-report path in docs.** The documented path omitted the `gate/` directory used by CLI/MCP/API.
4. **Stale copied `spec.yaml`.** Regeneration updated `pcbai.yaml` and KiCad files but did not update the copied example's original input spec file, leaving two different specs in the project directory.
5. **Unreadable DFM pad label.** Unnumbered mounting-hole pads rendered as an empty pad name in `dfm_small_annular_ring` messages.
6. **Source-tree coupling.** The router bridge path assumes the repository checkout layout; non-editable installs cannot route. This is acceptable only while editable source installation is the documented install path.
7. **Oversized journal payloads.** `journal_read` exposed the compressed whole-project inverse snapshot inline, which is correct for undo storage but unnecessarily large for agent context.

### Fixes made after run 2

- Added read-only MCP `spec_blocks` catalog output and taught manager/coder skills to use it.
- Corrected `render` and gate-report-path documentation.
- `generate` now writes the effective `spec.yaml` into the generated project and includes it in undo tracking.
- DFM messages now label empty pad numbers as `(unnumbered)`.
- `journal_read` summarizes inverse snapshots by default, with `include_inverse=true` available when full inverse data is explicitly needed.
- Documented that routing/block-catalog support currently requires the documented editable source checkout install.

A7 is clean on the repeated run, but the fixes above are post-run changes; they are validated by tests rather than by a third full agent session.
