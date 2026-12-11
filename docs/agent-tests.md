# External agent-host tests

Last updated: 2026-12-11

This file separates what has actually been tested from the remaining human/sign-in work. It must not be read as a claim that Claude Code, Codex, and Cursor have each completed a PCB design task.

## Verified without host credentials

- The MCP server itself starts as a stdio server. On 2026-12-11, `pcbai mcp doctor --json` reported `initialized: true`, **34 tools**, opened a temporary KiCad project, and completed a read-only `project_status` call. The command output was local software evidence only.
- The packaged Claude plugin contents are byte-identical to `skills/`; `python3 scripts/sync-claude-plugin.py --check` exited 0 on 2026-12-11. On 2026-12-10 the then-available Claude Code 2.1.341 binary validated the plugin package and listed all six role skills.
- The documented host installation shapes are regression-tested in `tests/repo/test_agent_surface_docs.py` and written in `docs/agent-hosts.md`.
- A genuinely separate Devin agent session completed the MCP-only I2C-header workflow. The failed first run and clean repeat run, including exact ordered MCP calls and resulting fixes, are recorded in `docs/agent-run-log.md`. This validates the MCP/tooling workflow with a separate agent host, but it is not evidence for Claude Code, Codex CLI, or Cursor specifically.

## Required host-by-host status

| Host | Configuration/plugin evidence | Separate-agent design task | Transcript/result |
|---|---|---|---|
| Claude Code | MCP add command and plugin validation were executed on 2026-12-10 in an isolated temporary home using Claude Code 2.1.341. | **Not run.** The run-3 VM has no `claude` binary or signed-in credentials. | No transcript exists. Do not infer one. |
| Codex CLI | `codex mcp add pcbai -- pcbai-mcp` was executed on 2026-12-10 in an isolated temporary home using Codex CLI 0.175.0 and produced the documented TOML entry. | **Not run.** The run-3 VM has no `codex` binary or signed-in credentials. | No transcript exists. Do not infer one. |
| Cursor | `.cursor/mcp.json` was generated and JSON-validated on 2026-12-10. | **Not run.** Cursor was not installed on the validation VM and the run-3 VM has no `cursor` binary. | No transcript exists. Do not infer one. |
| Devin | `.devin/mcp_config.json` was generated and JSON-validated on 2026-12-10. | **Run.** Separate sessions `adc78de55cdc402ca9effbeea89fd02c` and `9d6347aca5f7475baa791c06494bdd32` are recorded in `docs/agent-run-log.md`; the repeat run reached an unsigned `ready_for_signoff` gate on a sacrificial project copy. | Transcript-equivalent MCP call log: `docs/agent-run-log.md`. |

## Exact human steps needed to close the gap

For each of Claude Code, Codex CLI, and Cursor:

1. Install/sign in to the host on a machine the user controls. Do not put credentials in this repository.
2. Install PCBai from the checkout with the commands in `docs/agent-hosts.md` so `pcbai-mcp` is on `PATH`.
3. Configure the host using the exact one-command MCP setup in `docs/agent-hosts.md`.
4. Copy `examples/fast-test` to a sacrificial directory.
5. Run the host's 60-second first-task prompt from `docs/agent-hosts.md` and then ask it to add the documented I2C sensor header/pull-ups using only MCP tools.
6. Save the host transcript verbatim in `docs/agent-tests/<host>.md` or link a durable session URL if the host provides one.
7. Record the measured outcome in the table above: MCP tool count, files changed, journal entries, ERC/DRC counts, unrouted items, gate status, and whether the agent attempted any forbidden sign-off or physical-event command.

A pass requires a separate host agent, real MCP tool use, inspectable transcript evidence, no fabricated missing tool results, and no gate signing. Installation-only validation does not satisfy the external-agent requirement.
