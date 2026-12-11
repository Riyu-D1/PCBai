from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_all_agent_skills_have_agent_skills_frontmatter_and_required_sections() -> None:
    required_sections = ["Inputs", "Required method", "Output format", "Stop conditions", "Never"]
    for role in ["manager", "hardware", "coder", "cost", "firmware", "reviewer"]:
        path = ROOT / "skills" / role / "SKILL.md"
        text = path.read_text(encoding="utf-8")
        assert text.startswith("---\n"), role
        frontmatter = yaml.safe_load(text.split("---", 2)[1])
        assert frontmatter["name"] == f"pcbai-{role}"
        assert frontmatter["description"]
        for section in required_sections:
            if role == "manager" and section == "Required method":
                assert "## Required loop" in text
            else:
                assert f"## {section}" in text, f"{role}: {section}"
        assert "Never" in text
        if role in {"manager", "hardware", "coder"}:
            assert "not_implemented" in text or "missing" in text.lower()


def test_agent_host_metadata_exists_and_points_at_all_skills() -> None:
    marketplace = json.loads(read(".claude-plugin/marketplace.json"))
    plugin_ref = marketplace["plugins"][0]
    assert plugin_ref["source"] == "./plugins/pcbai"
    assert json.loads(read("skills/marketplace.json")) == marketplace
    manifest = json.loads(read("plugins/pcbai/.claude-plugin/plugin.json"))
    assert manifest["name"] == "pcbai"
    assert manifest["version"] == marketplace["plugins"][0]["version"]
    for role in ["manager", "hardware", "coder", "cost", "firmware", "reviewer"]:
        assert (ROOT / "plugins" / "pcbai" / "skills" / role / "SKILL.md").read_bytes() == (ROOT / "skills" / role / "SKILL.md").read_bytes(), role
    assert "pcbai status" in read("AGENTS.md")
    assert "gate sign" in read("AGENTS.md")
    assert "not_implemented" in read("skills/cursor-rules/pcbai.mdc")


def test_plugin_drift_check_is_read_only(tmp_path, monkeypatch) -> None:
    script = ROOT / "scripts" / "sync-claude-plugin.py"
    spec = importlib.util.spec_from_file_location("sync_claude_plugin", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    package = tmp_path / "pcbai"
    drift = package / "skills" / "manager" / "LOCAL_EDIT"
    drift.parent.mkdir(parents=True)
    drift.write_text("do not delete", encoding="utf-8")
    monkeypatch.setattr(module, "PACKAGE", package)

    assert module.check() is False
    assert drift.read_text(encoding="utf-8") == "do not delete"


def test_agent_host_docs_include_executed_install_shapes_and_first_tasks() -> None:
    text = read("docs/agent-hosts.md")
    for fragment in [
        "claude mcp add pcbai --scope user -- pcbai-mcp",
        "data=json.loads(p.read_text()) if p.exists() else {}",
        "claude plugin marketplace add /path/to/PCBai",
        "claude plugin install pcbai@pcbai-agent-skills",
        "codex mcp add pcbai -- pcbai-mcp",
        ".cursor/mcp.json",
        ".devin/mcp_config.json",
        "devin mcp add -s project pcbai -- pcbai-mcp",
        "60-second first task",
        "/pcbai-plan",
        "was not executed",
    ]:
        assert fragment in text, fragment
    assert text.count("60-second first task") >= 4
    assert "No host needs a JLCPCB account" in text
    assert "## Host setup" in read("docs/agents.md")
    assert "/pcbai-plan" in read("skills/manager/SKILL.md")
    assert "pcbai diff <revision> <project> --json" in read("skills/reviewer/SKILL.md")
    assert "import_lcsc_library" in read("skills/coder/SKILL.md")


def test_external_agent_host_test_status_is_explicitly_recorded() -> None:
    text = read("docs/agent-tests.md")
    for fragment in [
        "Claude Code",
        "Codex CLI",
        "Cursor",
        "Devin",
        "No transcript exists",
        "docs/agent-run-log.md",
        "Installation-only validation does not satisfy the external-agent requirement",
    ]:
        assert fragment in text, fragment
    assert text.count("**Not run.**") == 3


def test_surface_docs_cover_complete_cli_shape_and_honest_gaps() -> None:
    cli = read("docs/cli.md")
    for fragment in [
        "pcbai parts update",
        "pcbai parts search",
        "pcbai parts get",
        "pcbai parts alternatives",
        "pcbai bom fit",
        "pcbai bom export",
        "pcbai cpl export",
        "pcbai gerbers export",
        "pcbai gate run",
        "pcbai gate status",
        "pcbai gate sign",
        "pcbai spec from-text",
        "pcbai spec validate",
        "pcbai spec expand",
        "pcbai generate",
        "pcbai route",
        "pcbai pinmap",
        "pcbai fab-review",
        "pcbai library import-lcsc",
        "pcbai undo",
        "pcbai journal",
        "pcbai release",
        "pcbai doctor",
        "pcbai mcp serve",
        "pcbai serve",
    ]:
        assert fragment in cli, fragment
    assert "actually run" in cli
    assert "no result was fabricated" in cli
    assert "fixture" in cli

    mcp = read("docs/mcp-tools.md")
    for tool in [
        "project_open",
        "project_status",
        "design_graph",
        "component_get",
        "net_get",
        "render",
        "check_run",
        "erc_run",
        "drc_run",
        "commands_apply",
        "refill_zones",
        "journal_read",
        "undo",
        "parts_search",
        "parts_get",
        "parts_alternatives",
        "bom_fit",
        "bom_export",
        "cpl_export",
        "gerbers_export",
        "gate_run",
        "gate_status",
        "gate_sign",
        "spec_validate",
        "spec_expand",
        "generate",
        "route_run",
        "pinmap_export",
        "fab_review",
        "library_import_lcsc",
        "plan_read",
        "plan_update",
    ]:
        assert tool in mcp, tool
    assert "claude mcp add" in mcp
    assert "Always `not_implemented`" not in mcp
    assert "Generation, routing, and library-import evidence" in mcp
    assert "pcbai://project/plan" in mcp


def test_agents_doc_has_loop_and_honestly_labelled_worked_example() -> None:
    text = read("docs/agents.md")
    assert "```mermaid" in text
    assert "Work example" not in text  # exact heading is "Worked example"
    assert "## Worked example: what was actually run" in text
    assert "generated-board success story" in text
    assert "`ready_for_signoff`, unsigned" in text
    assert "fixture" in text
    assert "six separate agents were run" in text
