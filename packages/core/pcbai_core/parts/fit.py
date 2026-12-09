"""Part-fit scoring and alternatives."""

from __future__ import annotations

import re

from pcbai_core.models import Component, Evidence, FitResult, FitStatus, Part

from .normalize import normalize_package, packages_match
from .provider import PartsProvider


def score_fit(
    component: Component, part: Part | None, aliases: dict[str, str] | None = None
) -> FitResult:
    if component.dnp:
        return FitResult(status=FitStatus.dnp, notes=["component marked DNP"])
    if part is None:
        return FitResult(
            status=FitStatus.unfitted, package_match=False, notes=["no supplier part found"]
        )
    notes: list[str] = []
    pkg_match = (
        packages_match(component.footprint, part.package, aliases)
        if component.footprint and part.package
        else None
    )
    if pkg_match is False:
        notes.append(
            f"package mismatch: footprint normalizes to {normalize_package(component.footprint, aliases)}, supplier says {part.package}"
        )
    elif pkg_match is None and component.footprint and part.package:
        notes.append(f"package not independently verified: supplier package {part.package!r} is generic")
    pin_match = None
    expected = _pin_count_from_footprint(component.footprint)
    if expected is not None and part.pin_count is not None:
        pin_match = expected == part.pin_count
        if not pin_match:
            notes.append(f"pin count mismatch: footprint {expected}, supplier {part.pin_count}")
    status = FitStatus.fitted
    if part.stock is not None and part.stock <= 0:
        status = FitStatus.out_of_stock
    elif pkg_match is False or pin_match is False:
        status = FitStatus.mismatch
    return FitResult(
        status=status,
        package_match=pkg_match,
        pin_count_match=pin_match,
        notes=notes,
        evidence=[
            Evidence(kind="part-source", uri_or_text=part.source.url or part.source.provider)
        ],
    )


def find_alternatives(
    component: Component,
    provider: PartsProvider,
    limit: int = 5,
    aliases: dict[str, str] | None = None,
) -> list[tuple[Part, FitResult]]:
    query = " ".join(
        x for x in [component.value, normalize_package(component.footprint, aliases)] if x
    ).strip()
    candidates = provider.search(query or component.value, limit=limit * 3)
    scored = [(part, score_fit(component, part, aliases)) for part in candidates]
    fitted = [x for x in scored if x[1].status == FitStatus.fitted]
    fitted.sort(
        key=lambda x: (
            (x[0].stock or 0) <= 0,
            x[0].library_type.value != "Basic",
            -(x[0].stock or 0),
        )
    )
    return fitted[:limit]


def _pin_count_from_footprint(footprint: str) -> int | None:
    match = re.search(r"(?:SOIC|TSSOP|LQFP|QFN)[-_]?(\d+)", footprint, re.I)
    if match:
        return int(match.group(1))
    return (
        2
        if re.search(
            r"(?<![0-9])(0201|0402|0603|0805|1206|1210|2010|2512)(?![0-9])", footprint, re.I
        )
        else None
    )
