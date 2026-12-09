# PCBai MCP tools

Install and register the stdio server:

```bash
pip install -e packages/core -e packages/mcp
claude mcp add pcbai -- pcbai-mcp
```

The server speaks JSON-RPC over stdio and returns structured content. Missing backend algorithms produce `ok: false`, `error.code: "not_implemented"` rather than invented results.

## Exposed tools

- `pcbai_init_project`
- `pcbai_open_project`
- `pcbai_project_status`
- `pcbai_check_project`
- `pcbai_run_erc`
- `pcbai_run_drc`
- `pcbai_render_board`
- `pcbai_design_graph`
- `pcbai_resolve_parts`
- `pcbai_generate_bom`
- `pcbai_generate_cpl`
- `pcbai_export_gerbers`
- `pcbai_evaluate_gate`
- `pcbai_validate_spec`
- `pcbai_generate_design`
- `pcbai_route_board`
- `pcbai_generate_pinmap`
- `pcbai_review_fab_feedback`
- `pcbai_inspect_library`
- `pcbai_undo_command`
- `pcbai_read_journal`
- `pcbai_create_release`
- `pcbai_doctor`

All project-scoped tools take a `path` argument unless noted otherwise. `pcbai_create_release` additionally requires non-empty `signoff` naming the accountable human.

## Manual smoke test

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  | pcbai-mcp
```

The response to `tools/list` includes the tool inventory and JSON input schemas.
