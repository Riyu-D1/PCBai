from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_required_research_docs_exist_and_are_concrete():
    required = [
        "docs/research.md",
        "docs/architecture.md",
        "docs/licenses.md",
        "docs/formats/jlcpcb-bom-cpl.md",
        "CONTRIBUTING.md",
    ]
    for relative in required:
        text = read(relative)
        assert len(text) > 1000, relative
        assert "2026-12-09" in text or relative == "CONTRIBUTING.md", relative

    research = read("docs/research.md")
    assert research.count("https://") >= 10
    for project in [
        "kicad-jlcpcb-tools",
        "Fabrication-Toolkit",
        "jlcparts",
        "freerouting",
        "tscircuit-autorouter",
        "easyeda2kicad",
        "kicanvas",
    ]:
        assert project in research


def test_architecture_has_mermaid_and_safety_boundaries():
    architecture = read("docs/architecture.md")
    assert architecture.count("```mermaid") >= 4
    for phrase in ["single writer", "Human reviewer", "never an order", "Non-goals"]:
        assert phrase in architecture


def test_required_adrs_cover_decisions():
    expected = {
        "0001-language-split.md": ["Python", "TypeScript", "3.10"],
        "0002-own-sexpr-layer.md": ["S-expression", "round trips", "KiCad"],
        "0003-router-bridge.md": ["JSON", "Freerouting", "GPL"],
        "0004-parts-providers.md": ["fixture", "snapshot", "live"],
        "0005-web-stack.md": ["FastAPI", "React", "pnpm"],
        "0006-undo-model.md": ["inverse commands", "snapshots", "Journal"],
        "0007-agent-orchestration.md": ["single writer", "Human approval", "core engine"],
    }
    for filename, phrases in expected.items():
        text = read(f"docs/adr/{filename}")
        assert "Status: accepted" in text
        for phrase in phrases:
            assert phrase in text, f"{filename}: {phrase}"


def test_bom_cpl_format_doc_has_exact_headers_and_honesty():
    text = read("docs/formats/jlcpcb-bom-cpl.md")
    assert "Comment,Designator,Footprint,LCSC Part #" in text
    assert "Designator,Mid X,Mid Y,Rotation,Layer" in text
    assert "millimetres" in text
    assert "never invent" in text
    assert "does not prove assembler acceptance" in text


def test_workflows_and_action_are_valid_yaml():
    workflow_files = [
        ".github/workflows/ci.yml",
        ".github/workflows/kicad.yml",
        ".github/workflows/e2e.yml",
        "action.yml",
    ]
    parsed = {}
    for relative in workflow_files:
        parsed[relative] = yaml.safe_load(read(relative))
        assert parsed[relative], relative

    action = parsed["action.yml"]
    assert action["runs"]["using"] == "composite"
    assert "project" in action["inputs"]
    steps = action["runs"]["steps"]
    assert any(step.get("uses") == "actions/setup-python@v5" for step in steps)
    assert any("pcbai check" in step.get("run", "") for step in steps)
    assert any("$GITHUB_ACTION_PATH/packages/core" in step.get("run", "") for step in steps)


def test_workflows_use_required_tooling():
    for relative in ["ci", "e2e"]:
        text = read(f".github/workflows/{relative}.yml")
        assert 'python-version: "3.12"' in text
        assert "actions/setup-node@v4" in text
        assert "pnpm/action-setup@v4" in text

    ci = read(".github/workflows/ci.yml")
    assert "os: [macos-latest, windows-latest]" in ci
    assert "python-unit-${{ matrix.os }}" in ci
    assert "PYTHONIOENCODING: utf-8" in ci

    for relative in ["kicad", "e2e"]:
        text = read(f".github/workflows/{relative}.yml")
        assert 'python-version: "3.12"' in text
        assert "kicad/kicad:10.0-full" in text


def test_docs_do_not_overclaim_validation():
    combined = "\n".join(
        read(path)
        for path in [
            "docs/research.md",
            "docs/architecture.md",
            "docs/licenses.md",
            "docs/formats/jlcpcb-bom-cpl.md",
            "CONTRIBUTING.md",
        ]
    )
    forbidden = [
        "is proven on hardware.",
        "guaranteed manufacturable",
        "guaranteed to manufacture",
        "live stock is accurate",
        "production-ready",
    ]
    for phrase in forbidden:
        assert phrase not in combined
    assert "No PCBai-generated board has been ordered, assembled, or powered" in combined


def test_ci_web_filter_matches_workspace_package():
    package_name = '"@pcbai/web"'
    assert package_name in read("packages/web/package.json")
    for workflow in [".github/workflows/ci.yml", ".github/workflows/e2e.yml"]:
        text = read(workflow)
        assert "--filter pcbai-web" not in text
        assert "--filter @pcbai/web" in text


def test_kicad_workflow_runs_example_acceptance_and_uploads_order():
    text = read(".github/workflows/kicad.yml")
    assert "--severity-error --exit-code-violations" in text
    assert "--schematic-parity" in text
    assert "pcbai gate run examples/esp32s3-usbc-breakout --boards 5 --json" in text
    assert "actions/upload-artifact@v4" in text
    assert "uses: ./" in text
