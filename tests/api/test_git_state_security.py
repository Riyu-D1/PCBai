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
        handle.write(f"\n[core]\n\tfsmonitor = {hook}\n")
    (repo / "file.txt").write_text("data", encoding="utf-8")

    state = git_state_for(repo)

    assert state["present"] is True
    assert not marker.exists()
