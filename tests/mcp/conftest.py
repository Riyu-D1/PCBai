from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_CORE_CONFTEST = Path(__file__).parents[1] / "core" / "conftest.py"
_spec = importlib.util.spec_from_file_location("pcbai_core_test_fixtures", _CORE_CONFTEST)
assert _spec and _spec.loader
_fixtures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixtures)


@pytest.fixture()
def mcp_project_dir(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    root.mkdir()
    (root / "demo.kicad_sch").write_text(_fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (root / "demo.kicad_pcb").write_text(_fixtures.PCB_WITH_PARTS, encoding="utf-8")
    (root / "demo.kicad_pro").write_text(json.dumps(_fixtures.PRO), encoding="utf-8")
    (root / ".pcbai").mkdir()
    return root
