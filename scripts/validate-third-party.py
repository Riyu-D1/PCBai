#!/usr/bin/env python3
"""Validate PCBai against pinned third-party KiCad projects.

The projects are public upstream fixtures downloaded at pinned commits. They are
copied into a temporary workspace before any output is written. An empty,
labelled fixture database makes BOM fitting deterministic without presenting
fixture rows as real supplier data.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = REPO_ROOT / "tests" / "fixtures" / "third-party-projects.json"


@dataclass
class ProjectSpec:
    id: str
    url: str
    commit: str
    license: str
    project_file: str
    checkout_paths: list[str]
    kicad_generation: str
    coverage: list[str]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProjectSpec:
        return cls(
            id=str(data["id"]),
            url=str(data["url"]),
            commit=str(data["commit"]),
            license=str(data["license"]),
            project_file=str(data["project_file"]),
            checkout_paths=[str(x) for x in data["checkout_paths"]],
            kicad_generation=str(data.get("kicad_generation", "")),
            coverage=[str(x) for x in data.get("coverage", [])],
        )


def run(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged["GIT_LFS_SKIP_SMUDGE"] = "1"
    if env:
        merged.update(env)
    return subprocess.run(cmd, cwd=cwd, env=merged, text=True, capture_output=True, check=False)


def require_ok(result: subprocess.CompletedProcess[str], context: str) -> None:
    if result.returncode != 0:
        raise RuntimeError(f"{context} failed ({result.returncode}): {result.stderr[-1200:] or result.stdout[-1200:]}")


def sparse_patterns(paths: list[str]) -> list[str]:
    patterns: list[str] = []
    for raw in paths:
        cleaned = raw.strip("/")
        if not cleaned:
            patterns.append("/*")
        else:
            patterns.append(f"/{cleaned}/")
    return patterns


def ensure_checkout(spec: ProjectSpec, cache_root: Path) -> Path:
    repo_dir = cache_root / spec.id / "repo"
    head_file = cache_root / spec.id / "head"
    if repo_dir.exists() and head_file.exists() and head_file.read_text().strip() == spec.commit:
        return repo_dir
    if repo_dir.parent.exists():
        shutil.rmtree(repo_dir.parent)
    repo_dir.mkdir(parents=True)
    for cmd in (
        ["git", "init", "-q"],
        ["git", "remote", "add", "origin", spec.url],
        ["git", "sparse-checkout", "init", "--no-cone"],
        ["git", "sparse-checkout", "set", *sparse_patterns(spec.checkout_paths)],
    ):
        require_ok(run(cmd, cwd=repo_dir), f"{spec.id}: {' '.join(cmd[:2])}")
    require_ok(
        run(["git", "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", spec.commit], cwd=repo_dir),
        f"{spec.id}: pinned fetch",
    )
    require_ok(run(["git", "checkout", "-q", "--detach", "FETCH_HEAD"], cwd=repo_dir), f"{spec.id}: checkout")
    head_file.write_text(spec.commit + "\n", encoding="utf-8")
    return repo_dir


def copy_project(spec: ProjectSpec, repo_dir: Path, workspace: Path) -> Path:
    rel = Path(spec.project_file).parent
    source_root = repo_dir if str(rel) == "." else repo_dir / rel
    if not source_root.exists():
        raise FileNotFoundError(f"{spec.id}: sparse checkout did not produce {source_root}")
    target = workspace / spec.id / "project"
    if target.exists():
        shutil.rmtree(target)
    ignore = shutil.ignore_patterns(".git", "output", "build", "__pycache__")
    shutil.copytree(source_root, target, ignore=ignore)
    project_file = target / Path(spec.project_file).name
    if not project_file.exists():
        raise FileNotFoundError(f"{spec.id}: copied project file missing: {project_file}")
    return target


def write_fixture_config(project_dir: Path, fixture_db: Path) -> None:
    from pcbai_core.parts.fixture import initialize_fixture_db

    initialize_fixture_db(fixture_db, [])
    config_path = project_dir / "pcbai.yaml"
    config: dict[str, Any] = {}
    if config_path.exists():
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            config = loaded
    config.setdefault("version", 1)
    config.setdefault("name", project_dir.name)
    config["parts"] = {"provider": "fixture", "database": str(fixture_db)}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


def cli_json(args: list[str], cwd: Path) -> dict[str, Any]:
    env = os.environ.copy()
    pythonpath = os.pathsep.join(str(REPO_ROOT / x) for x in ("packages/core", "packages/cli"))
    env["PYTHONPATH"] = pythonpath + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    result = subprocess.run(
        [sys.executable, "-m", "pcbai_cli.main", *args, "--json"],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"cli {' '.join(args)} failed: {result.stderr[-1200:] or result.stdout[-1200:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"cli {' '.join(args)} did not emit JSON: {result.stdout[-500:]}") from exc
    if payload.get("ok") is not True:
        raise RuntimeError(f"cli {' '.join(args)} returned not-ok: {str(payload)[:1000]}")
    return payload


def validate_one(spec: ProjectSpec, cache_root: Path, workspace_root: Path) -> dict[str, Any]:
    from pcbai_core.fab.gate import run_gate
    from pcbai_core.fab.project import export_bom, export_cpl, export_gerbers
    from pcbai_core.graph.build import build_design_graph
    from pcbai_core.kicad.project import open_project
    from pcbai_core.parts.bom import fit_bom
    from pcbai_core.parts.fixture import FixturePartsProvider

    repo_dir = ensure_checkout(spec, cache_root)
    workspace = workspace_root / spec.id
    project_dir = copy_project(spec, repo_dir, workspace_root)
    fixture_db = workspace / "fixture.sqlite"
    write_fixture_config(project_dir, fixture_db)
    board_file = project_dir / Path(spec.project_file).name

    open_payload = cli_json(["open", str(board_file)], project_dir)
    check_payload = cli_json(["check", str(board_file)], project_dir)
    project = open_project(board_file)
    graph = build_design_graph(project)
    if not graph.components:
        raise AssertionError(f"{spec.id}: no schematic/PCB components parsed")
    if not graph.placements:
        raise AssertionError(f"{spec.id}: no PCB placements parsed")

    provider = FixturePartsProvider(fixture_db)
    lines = fit_bom(graph, provider, boards=1, margin=0.2)
    if not lines:
        raise AssertionError(f"{spec.id}: BOM fitting produced no lines")
    exports = workspace / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    bom = export_bom(project, exports / "BOM.csv", provider, boards=1, margin=0.2, fitted_lines=lines)
    cpl = export_cpl(project, exports / "CPL.csv")
    gerbers = export_gerbers(project, exports / "fabrication")
    if not bom["bom_csv"].exists() or not cpl["cpl_csv"].exists() or not gerbers["zip"].exists():
        raise AssertionError(f"{spec.id}: expected BOM/CPL/Gerber outputs were not written")

    report = run_gate(project, boards=1, margin=0.2, provider=provider, write_artifacts=False)
    return {
        "id": spec.id,
        "url": spec.url,
        "commit": spec.commit,
        "license": spec.license,
        "kicad_generation": spec.kicad_generation,
        "coverage": spec.coverage,
        "open_ok": open_payload["ok"],
        "check_findings": len(check_payload["data"].get("findings", [])),
        "components": len(graph.components),
        "nets": len(graph.nets),
        "placements": len(graph.placements),
        "bom_lines": len(lines),
        "fitted_lines": sum(1 for line in lines if line.fit.status.value == "fitted"),
        "gate_status": report.status.value,
        "erc_errors": report.erc.errors,
        "drc_errors": report.drc.errors,
        "blocking_findings": len(report.blocking),
        "exports": {
            "bom": bom["bom_csv"].stat().st_size,
            "cpl": cpl["cpl_csv"].stat().st_size,
            "gerbers_zip": gerbers["zip"].stat().st_size,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(os.environ.get("PCBAI_THIRD_PARTY_CACHE", Path.home() / ".cache" / "pcbai" / "third-party")))
    parser.add_argument("--work", type=Path, default=None, help="Workspace to reuse/keep; default is a temporary directory")
    parser.add_argument("--report", type=Path, default=None, help="Write a JSON validation report")
    parser.add_argument("--project", action="append", help="Validate only the named fixture id; repeatable")
    parser.add_argument("--list", action="store_true", help="List fixture ids without downloading or validating")
    parser.add_argument("--prepare-only", action="store_true", help="Download/copy fixtures and write pcbai.yaml without running KiCad validation")
    args = parser.parse_args()

    specs = [ProjectSpec.from_dict(x) for x in json.loads(MANIFEST.read_text(encoding="utf-8"))]
    if args.project:
        wanted = set(args.project)
        specs = [spec for spec in specs if spec.id in wanted]
        missing = wanted - {spec.id for spec in specs}
        if missing:
            parser.error(f"unknown project ids: {sorted(missing)}")
    if args.list:
        for spec in specs:
            print(f"{spec.id}: {spec.url} ({spec.license}, {spec.kicad_generation})")
        return 0

    if args.prepare_only:
        if not args.work:
            parser.error("--prepare-only requires --work so the copied projects remain available")
        args.cache.mkdir(parents=True, exist_ok=True)
        args.work.mkdir(parents=True, exist_ok=True)
        prepared: list[dict[str, str]] = []
        for spec in specs:
            repo_dir = ensure_checkout(spec, args.cache)
            project_dir = copy_project(spec, repo_dir, args.work)
            fixture_db = args.work / spec.id / "fixture.sqlite"
            write_fixture_config(project_dir, fixture_db)
            prepared.append({"id": spec.id, "path": str(project_dir), "project_file": str(project_dir / Path(spec.project_file).name)})
            print(f"[third-party] prepared {spec.id}: {project_dir}", flush=True)
        manifest_path = args.work / "prepared-projects.json"
        manifest_path.write_text(json.dumps(prepared, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"ok": True, "prepared": len(prepared), "manifest": str(manifest_path)}, sort_keys=True))
        return 0

    args.cache.mkdir(parents=True, exist_ok=True)
    if args.work:
        args.work.mkdir(parents=True, exist_ok=True)
        workspace_root = args.work
        cleanup = None
    else:
        cleanup = tempfile.TemporaryDirectory(prefix="pcbai-third-party-")
        workspace_root = Path(cleanup.name)

    results: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    try:
        for spec in specs:
            print(f"[third-party] validating {spec.id} ({spec.kicad_generation})", flush=True)
            try:
                result = validate_one(spec, args.cache, workspace_root)
            except Exception as exc:
                failures.append({"id": spec.id, "error": str(exc)})
                print(f"[third-party] FAIL {spec.id}: {exc}", flush=True)
            else:
                results.append(result)
                print(
                    f"[third-party] ok {spec.id}: {result['components']} components, "
                    f"{result['placements']} placements, gate {result['gate_status']}",
                    flush=True,
                )
    finally:
        if cleanup is not None and not failures:
            cleanup.cleanup()

    payload = {"ok": not failures and len(results) == len(specs), "results": results, "failures": failures}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "validated": len(results), "failed": len(failures)}, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
