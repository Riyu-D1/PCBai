import subprocess
from pathlib import Path

from pcbai_api.app import git_state_for


def test_git_state_disables_repository_fsmonitor_hook(tmp_path: Path) -> None:
    hook = tmp_path / "fsmon-hook"
    marker = tmp_path / "fsmonitor-executed"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\nexit 0\n", encoding="utf-8")
    hook.chmod(0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    with (repo / ".git" / "config").open("a", encoding="utf-8") as handle:
        # Forward slashes only: backslashes are escape characters in git
        # config values, so a native Windows path would corrupt the file.
        handle.write(f"\n[core]\n\tfsmonitor = {hook.as_posix()}\n")
    (repo / "file.txt").write_text("data", encoding="utf-8")

    state = git_state_for(repo)

    assert state["present"] is True
    assert not marker.exists()


def test_watch_signature_tracks_gate_and_kicad_reports(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from pcbai_api.app import _watch_signature

    project = tmp_path / "demo"
    project.mkdir()
    p = SimpleNamespace(
        name="demo",
        path=project,
        sch_path=project / "demo.kicad_sch",
        pcb_path=project / "demo.kicad_pcb",
        pro_path=project / "demo.kicad_pro",
    )
    before = _watch_signature(p)
    report = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report.parent.mkdir(parents=True)
    report.write_text("{}", encoding="utf-8")

    assert _watch_signature(p) != before

    before = _watch_signature(p)
    erc = project / "build" / "pcbai" / "reports" / "erc-demo.json"
    erc.parent.mkdir(parents=True, exist_ok=True)
    erc.write_text("{}", encoding="utf-8")
    assert _watch_signature(p) != before

    before = _watch_signature(p)
    (project / "demo.kicad_pro").write_text("{}", encoding="utf-8")
    assert _watch_signature(p) != before
