from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_desktop_package_targets_and_native_integration() -> None:
    package = json.loads((ROOT / "packages" / "desktop" / "package.json").read_text())
    build = package["build"]
    assert "dmg" in build["mac"]["target"]
    assert "nsis" in build["win"]["target"]
    assert "AppImage" in build["linux"]["target"]
    assert "deb" in build["linux"]["target"]
    assert build["mac"]["identity"] is None
    assert any(item["ext"] == "kicad_pro" for item in build["fileAssociations"])
    assert any(item["to"] == "sidecar" for item in build["extraResources"])
    assert "electron" in package["devDependencies"]
    assert "electron-builder" in package["devDependencies"]


def test_desktop_release_workflow_builds_sidecar_and_draft_release() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "desktop-release.yml").read_text())
    triggers = workflow.get("on") or workflow.get(True)
    assert "workflow_dispatch" in triggers
    build = workflow["jobs"]["build-installer"]
    assert build["strategy"]["matrix"]["os"] == ["macos-15-intel", "macos-15", "windows-latest", "ubuntu-latest"]
    steps = "\n".join(str(step.get("run", "")) for step in build["steps"])
    assert "PyInstaller" in steps
    assert "electron-builder" in steps
    release = workflow["jobs"]["draft-release"]["steps"][-1]["with"]
    assert release["draft"] is True
    assert "*.dmg" in release["files"]
    assert "*.AppImage" in release["files"]
    assert "*.deb" in release["files"]


def test_resource_root_prefers_desktop_environment(monkeypatch, tmp_path: Path) -> None:
    from pcbai_core.resources import resource_root

    monkeypatch.setenv("PCBAI_RESOURCE_ROOT", str(tmp_path))
    assert resource_root() == tmp_path.resolve()
    monkeypatch.delenv("PCBAI_RESOURCE_ROOT")
    assert (resource_root() / "packages" / "core").exists()


def test_router_bridge_desktop_node_environment(monkeypatch, tmp_path: Path) -> None:
    from pcbai_core.gen.router_bridge import bridge_available, bridge_dir, node_executable

    bridge = tmp_path / "router-bridge"
    bridge.mkdir()
    (bridge / "index.js").write_text("// test", encoding="utf-8")
    monkeypatch.setenv("PCBAI_ROUTER_BRIDGE_DIR", str(bridge))
    monkeypatch.setenv("PCBAI_NODE", "/custom/electron")
    assert bridge_dir() == bridge.resolve()
    assert node_executable() == "/custom/electron"
    assert bridge_available()[0] is True


def test_api_sidecar_entrypoint_importable() -> None:
    import pcbai_api.sidecar

    assert callable(pcbai_api.sidecar.main)


def test_desktop_main_uses_sidecar_token_and_resources() -> None:
    main = (ROOT / "packages" / "desktop" / "main.cjs").read_text()
    preload = (ROOT / "packages" / "desktop" / "preload.cjs").read_text()
    assert "PCBAI_API_TOKEN" in main
    assert "PCBAI_RESOURCE_ROOT" in main
    assert "PCBAI_NODE_IS_ELECTRON" in main
    assert "safeStorage" in main
    assert "open-project-file" in main
    assert "--pcbai-api-base=" in preload
    assert "getPathForFile" in preload


def test_frozen_sidecar_does_not_use_api_executable_as_python(monkeypatch) -> None:
    import sys

    from pcbai_core.gen.kicad_python import pcbnew_python_executable

    monkeypatch.delenv("PCBAI_KICAD_PYTHON", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "executable", "/tmp/frozen-pcbai-api")
    assert pcbnew_python_executable() != sys.executable
    monkeypatch.setenv("PCBAI_KICAD_PYTHON", "/opt/kicad-python")
    assert pcbnew_python_executable() == "/opt/kicad-python"


def test_macos_release_builds_native_sidecars_per_architecture() -> None:
    workflow = (ROOT / ".github" / "workflows" / "desktop-release.yml").read_text()
    assert "macos-15-intel) pnpm --filter @pcbai/desktop exec electron-builder --publish never --mac --x64" in workflow
    assert "macos-15) pnpm --filter @pcbai/desktop exec electron-builder --publish never --mac --arm64" in workflow


def test_pcbnew_python_probes_path_candidates(monkeypatch) -> None:
    import sys

    from pcbai_core.gen import kicad_python

    monkeypatch.delenv("PCBAI_KICAD_PYTHON", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "executable", "/tmp/frozen-pcbai-api")
    monkeypatch.setattr(kicad_python.shutil, "which", lambda name: {"python3": "/custom/python3", "python": "/usr/bin/python"}.get(name))
    monkeypatch.setattr(kicad_python.Path, "exists", lambda path: str(path).replace("\\", "/") == "/usr/bin/python3")
    calls: list[str] = []

    def probe(command, *_args, **_kwargs):
        calls.append(command[0])
        class Result:
            returncode = 1 if command[0] == "/custom/python3" else 0
        return Result()

    monkeypatch.setattr(kicad_python.subprocess, "run", probe)
    kicad_python._detect_pcbnew_python.cache_clear()
    assert kicad_python.pcbnew_python_executable() == "/usr/bin/python3"
    assert calls == ["/usr/bin/python3"]


def test_missing_pcbnew_detection_is_not_sticky(monkeypatch) -> None:
    import sys

    from pcbai_core.gen import kicad_python

    monkeypatch.delenv("PCBAI_KICAD_PYTHON", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", "C:/pcbai/pcbai-api.exe")
    monkeypatch.setattr(kicad_python.shutil, "which", lambda name: "C:/Python313/python.exe" if name == "python" else None)
    monkeypatch.setattr(kicad_python.Path, "exists", lambda _path: False)
    monkeypatch.setattr(kicad_python, "_has_pcbnew", lambda command: False)
    kicad_python._detect_pcbnew_python.cache_clear()
    assert kicad_python.pcbnew_python_executable() == "C:/Python313/python.exe"
    monkeypatch.setattr(kicad_python, "_has_pcbnew", lambda command: command == "C:/Python313/python.exe")
    assert kicad_python.pcbnew_python_executable() == "C:/Python313/python.exe"
