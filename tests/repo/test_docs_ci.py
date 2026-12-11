from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_readme_status_and_what_it_does_are_current():
    text = read("README.md")
    assert "> Status: early development. Nothing here is proven on hardware. Treat every output as a draft that a human must check before ordering." in text
    status_line = next(line for line in text.splitlines() if line.startswith("> Status:"))
    assert "VitalQ" not in status_line
    what_it_does = text.split("## What it does", 1)[1].split("## What it does not do", 1)[0]
    assert "wired or hierarchical schematics" in what_it_does
    assert "netlist-informed placement" in what_it_does
    assert "dated public parts snapshot" in what_it_does
    assert "click-to-select inspectors" in what_it_does
    assert "not validated engineering" in what_it_does


def test_third_party_import_manifest_and_ci_are_documented():
    import json

    manifest_path = ROOT / "tests" / "fixtures" / "third-party-projects.json"
    assert manifest_path.exists()
    projects = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(projects) >= 5
    for project in projects:
        assert project["url"].startswith("https://github.com/")
        assert len(project["commit"]) == 40
        assert project["license"]
        assert project["project_file"].endswith(".kicad_pcb")
        assert project["checkout_paths"]
    assert (ROOT / "scripts" / "validate-third-party.py").exists()
    assert "validate-third-party.py" in read(".github/workflows/kicad.yml")
    e2e = read(".github/workflows/e2e.yml")
    assert "validate-third-party.py --prepare-only" in e2e
    assert "validate-third-party-open.mjs" in e2e
    assert (ROOT / "packages" / "web" / "scripts" / "validate-third-party-open.mjs").exists()
    fixture_readme = read("tests/fixtures/README.md")
    for project in projects:
        assert project["url"] in fixture_readme
        assert project["license"] in fixture_readme


def test_kicad_checks_exports_and_gate_run_cross_platform_in_ci():
    workflow = yaml.safe_load(read(".github/workflows/kicad.yml"))
    job = workflow["jobs"]["kicad-cross-platform"]
    assert set(job["strategy"]["matrix"]["os"]) == {"macos-latest", "windows-latest"}
    run_steps = "\n".join(str(step.get("run", "")) for step in job["steps"])
    assert "choco install kicad" in run_steps
    assert '10.*) ;;' in run_steps
    assert "brew install --cask kicad" in run_steps
    assert "pcbai check examples/fast-test" in run_steps
    assert "pcbai gerbers export examples/fast-test" in run_steps
    assert "pcbai gate run examples/fast-test" in run_steps
    assert "example-acceptance" in workflow["jobs"]


def test_validate_third_party_script_lists_projects():
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate-third-party.py"), "--list"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "megadesk" in result.stdout
    assert "nest-mini-drop-in-pcb" in result.stdout


def test_progress_truthfulness_legend_and_superseded_numbers():
    text = read("docs/progress.md")
    assert "`[~]` means partial" in text
    assert "literal rotation-import requirement" in text
    assert "detection plus documentation only" in text
    assert "$53.58" not in text
    assert "1826 `(segment` entries" not in text
    assert "still need real-project use review" not in text


def test_jlcpcb_rules_interpretation_is_documented():
    text = read("docs/formats/jlcpcb-rules.md")
    assert "2026-12-10" in text
    assert "https://jlcpcb.com/capabilities/pcb-capabilities" in text
    assert "not guaranteed manufacturable" in text
    assert "0.10/0.10 mm" in text
    assert "0.09/0.09 mm" in text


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
