"""End-to-end generation pipeline: spec -> schematic + pcb + report."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..kicad.project import project_file_template
from ..kicad.sexpr import child_value, write_file
from ..models import RouterResult
from .expand import expand_spec
from .pcb import apply_traces, auto_board_size, build_pcb
from .router_bridge import run_router
from .schematic import build_schematic
from .spec import validate_spec_text


@dataclass
class GenerateResult:
    ok: bool
    project_dir: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unrouted_nets: list[str] = field(default_factory=list)
    router: RouterResult | None = None
    files: list[str] = field(default_factory=list)


def generate(
    spec_text: str,
    out_dir: str | Path,
    route: bool = True,
    name: str | None = None,
    overwrite: bool = False,
) -> GenerateResult:
    spec, errors = validate_spec_text(spec_text)
    out = Path(out_dir)
    if spec is None:
        return GenerateResult(ok=False, project_dir=str(out), errors=errors)

    board = spec.board
    board_name = name or str(board.get("name") or "pcbai-board")
    design = expand_spec(spec)

    size = board.get("size_mm", "auto")
    if size == "auto":
        width, height = auto_board_size(design)
    else:
        width, height = float(size[0]), float(size[1])

    out.mkdir(parents=True, exist_ok=True)
    sch_path = out / f"{board_name}.kicad_sch"
    pcb_path = out / f"{board_name}.kicad_pcb"
    pro_path = out / f"{board_name}.kicad_pro"
    yaml_path = out / "pcbai.yaml"
    existing = [path for path in (sch_path, pcb_path, pro_path, yaml_path) if path.exists()]
    if existing and not overwrite:
        return GenerateResult(
            ok=False,
            project_dir=str(out),
            errors=[
                "refusing to overwrite existing generated project files: "
                + ", ".join(path.name for path in existing)
                + "; choose an empty output directory or pass overwrite=True"
            ],
        )

    sch = build_schematic(design, project=board_name)
    sheet_uuid = child_value(sch, "uuid")
    write_file(sch_path, [sch])

    pcb, placements = build_pcb(
        design,
        width,
        height,
        shape=str(board.get("shape", "rect")),
        project=board_name,
        sheetfile=sch_path.name,
        sheet_uuid=sheet_uuid,
    )

    pcbai_yaml = {
        "version": 1,
        "name": board_name,
        "spec": yaml.safe_load(spec_text),
        "generated": True,
        "generator": "pcbai_core.gen",
    }
    (out / "pcbai.yaml").write_text(yaml.safe_dump(pcbai_yaml, sort_keys=False), encoding="utf-8")

    result = GenerateResult(
        ok=True,
        project_dir=str(out),
        warnings=list(design.warnings),
        files=[str(sch_path), str(pcb_path), str(pro_path)],
    )

    if route:
        outcome = run_router(design, placements, width, height)
        router = outcome.result
        result.router = router
        result.unrouted_nets = router.unrouted_nets
        if router.message:
            result.warnings.append(router.message)
        # traces are written back only when the router actually produced
        # them; an honest unrouted ratsnest is better than invented copper.
        if router.ok and outcome.traces:
            added = apply_traces(pcb, outcome.traces, outcome.vias)
            result.warnings.append(f"router wrote {added} trace segments/vias")
    else:
        result.unrouted_nets = sorted(design.nets.keys())

    write_file(pcb_path, [pcb])
    pro_path.write_text(json.dumps(project_file_template(board_name), indent=2) + "\n", encoding="utf-8")
    return result
