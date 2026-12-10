#!/usr/bin/env python3
"""Copy canonical PCBai role skills into the Claude plugin package."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = ["manager", "hardware", "coder", "cost", "firmware", "reviewer"]
PACKAGE = ROOT / "plugins" / "pcbai"


def build() -> None:
    skills_target = PACKAGE / "skills"
    if skills_target.exists():
        shutil.rmtree(skills_target)
    for role in ROLES:
        shutil.copytree(ROOT / "skills" / role, skills_target / role)
    manifest = {
        "name": "pcbai",
        "version": "0.1.0",
        "description": "Evidence-first PCBai workflow roles and command guidance",
        "author": {"name": "PCBai"},
        "license": "MIT",
        "keywords": ["kicad", "pcb", "jlcpcb", "agents"],
    }
    manifest_path = PACKAGE / ".claude-plugin" / "plugin.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def check() -> bool:
    before = {p.relative_to(PACKAGE): p.read_bytes() for p in PACKAGE.rglob("*") if p.is_file()}
    build()
    after = {p.relative_to(PACKAGE): p.read_bytes() for p in PACKAGE.rglob("*") if p.is_file()}
    return before == after


if __name__ == "__main__":
    if "--check" in sys.argv:
        raise SystemExit(0 if check() else 1)
    build()
