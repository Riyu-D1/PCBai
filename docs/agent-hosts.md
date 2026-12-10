# Agent host setup

PCBai is host-neutral: the host coding agent supplies the reasoning, while PCBai supplies KiCad-aware tools through MCP. No host needs a JLCPCB account, API token, or paid external service for the local workflow.

Validated on 2026-12-10 with Claude Code 2.1.341 and Codex CLI 0.175.0 in isolated temporary homes. Cursor and Devin configuration files were written and JSON-validated with the exact commands below; their host binaries were not present on the validation VM, so no host UI sign-in or paid service was used.

## 1. Install the local PCBai commands once

From a PCBai checkout:

```bash
python3 -m pip install -e ./packages/core -e ./packages/cli -e ./packages/mcp
pcbai doctor --json
pcbai mcp doctor --json
```

`pcbai-mcp` must be on the host agent's `PATH`. It is a stdio MCP server and normally stays silent until the host connects.

Use a sacrificial copy for the first task:

```bash
cp -R examples/fast-test /tmp/pcbai-first-task
```

## 2. Claude Code

### MCP server — one command

```bash
claude mcp add pcbai --scope user -- pcbai-mcp
```

Verify:

```bash
claude mcp list
```

Expected shape: a `pcbai` stdio server whose command is `pcbai-mcp`. This exact add command was executed; in an untrusted folder Claude reports `Not checked` until the folder is trusted, which is normal.

### Plugin roles — marketplace install

From a local checkout:

```bash
claude plugin marketplace add /path/to/PCBai
claude plugin install pcbai@pcbai-agent-skills
claude plugin details pcbai
```

After this branch chain lands on `main`, the same plugin can be installed directly from GitHub:

```bash
claude plugin install pcbai --marketplace Riyu-D1/PCBai
```

The plugin contains six skills: manager, hardware, coder, cost, firmware, and reviewer. `claude plugin validate .` and `claude plugin details pcbai` were executed against this repository; the details output lists all six skills.

### 60-second first task

```text
Use the pcbai-manager skill's /pcbai-plan entrypoint on /tmp/pcbai-first-task. Bootstrap .pcbai/PLAN.md from pcbai status/check/gate status/journal, write exactly one next specialist task, and stop before mutating KiCad files or signing anything.
```

Expected result in about a minute: `.pcbai/PLAN.md` exists, contains Goal / Constraints / Current state / Task list / Decisions / Open questions for human, and the agent returns one bounded specialist brief.

## 3. Cursor

Cursor reads project MCP configuration from `.cursor/mcp.json` (or user configuration from `~/.cursor/mcp.json`). From the KiCad project root, this one command writes the project config:

```bash
python3 -c 'import json,pathlib; p=pathlib.Path(".cursor/mcp.json"); p.parent.mkdir(parents=True,exist_ok=True); data=json.loads(p.read_text()) if p.exists() else {}; data.setdefault("mcpServers",{})["pcbai"]={"command":"pcbai-mcp","args":[]}; p.write_text(json.dumps(data,indent=2)+"\n")'
```

The resulting `mcpServers` object contains the entry below; existing top-level settings and other MCP servers are preserved:

```json
{
  "pcbai": {
    "command": "pcbai-mcp",
    "args": []
  }
}
```

Restart Cursor or reload the project after writing it.

### 60-second first task

```text
Open /tmp/pcbai-first-task with the pcbai MCP server. Use project_open and project_status, inspect the journal, then use the pcbai-manager /pcbai-plan workflow to create .pcbai/PLAN.md and one next specialist brief. Do not mutate KiCad files or sign the gate.
```

Expected result: Cursor uses MCP tools for facts rather than reading S-expressions as its primary source, and only `.pcbai/PLAN.md` changes.

## 4. Codex CLI

Codex 0.175.0 has a native MCP command. This one command was executed in an isolated home:

```bash
codex mcp add pcbai -- pcbai-mcp
```

Verify:

```bash
codex mcp list
codex mcp get pcbai
```

The generated `~/.codex/config.toml` shape is:

```toml
[mcp_servers.pcbai]
command = "pcbai-mcp"
```

### 60-second first task

```text
In /tmp/pcbai-first-task, use the pcbai MCP server for project_open/project_status and journal inspection. Follow the pcbai-manager /pcbai-plan entrypoint: write .pcbai/PLAN.md with exactly one next specialist task, then stop. Do not edit .kicad_sch or .kicad_pcb and do not sign anything.
```

Expected result: Codex creates the plan and reports the measured gate/status rather than inferring design state from filenames.

## 5. Devin CLI / local Devin

Devin v3000.3+ reads project MCP servers from `.devin/mcp_config.json`. From the project root, this one command writes that config:

```bash
python3 -c 'import json,pathlib; p=pathlib.Path(".devin/mcp_config.json"); p.parent.mkdir(parents=True,exist_ok=True); data=json.loads(p.read_text()) if p.exists() else {}; data.setdefault("mcpServers",{})["pcbai"]={"command":"pcbai-mcp","args":[]}; p.write_text(json.dumps(data,indent=2)+"\n")'
```

The resulting `mcpServers` object contains the entry below; existing top-level settings and other MCP servers are preserved:

```json
{
  "pcbai": {
    "command": "pcbai-mcp",
    "args": []
  }
}
```

If the official Devin CLI is installed, the equivalent command is:

```bash
devin mcp add -s project pcbai -- pcbai-mcp
```

Verify with:

```bash
devin mcp list
```

The JSON-writing command was executed and JSON-validated. The Devin CLI command is included from the current Devin documentation but was not executed on the validation VM because no official `devin` binary was installed.

### 60-second first task

```text
Open /tmp/pcbai-first-task. Use the pcbai MCP server for project_open, project_status, and journal_read. Follow the pcbai-manager /pcbai-plan entrypoint to create .pcbai/PLAN.md and exactly one specialist brief; do not mutate KiCad files or sign gates.
```

Expected result: the session creates only the plan and uses `journal_read` rather than opening `.pcbai/journal.jsonl` as a normal text file.

## 6. What the first task proves

A successful first run demonstrates that:

- the host can start `pcbai-mcp` as a stdio server;
- `project_open` and `project_status` return structured project facts;
- the manager role can bootstrap `.pcbai/PLAN.md` without editing KiCad files;
- the web app's Agents screen can then show the plan, actor journal, pending human questions, and a copyable specialist brief.

Do not judge success by a polished prose answer. Inspect `.pcbai/PLAN.md` and, when available, open the PCBai web app's Agents screen for the same project.

## 7. Role boundaries in every host

- Manager owns `.pcbai/PLAN.md` and delegates one bounded task at a time.
- Hardware makes electrical/physical judgments.
- Coder applies only structured invertible PCBai commands; `skills/coder/SKILL.md` lists every command type with example payloads.
- Cost proposes swaps but never applies them.
- Firmware consumes pin maps and reports conflicts.
- Reviewer uses `pcbai diff <revision> <project> --json` for git comparisons and independently verifies evidence.
- No agent signs `pcbai gate sign`; only the human does that after reviewing the gate.
