"""Dry-run supplier fitting for expanded generation specs."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pcbai_core.models import Component
from pcbai_core.parts.fit import score_fit
from pcbai_core.parts.provider import PartsProvider

from .expand import ExpandedDesign


def parts_fit_for_expanded_design(design: ExpandedDesign, provider: PartsProvider) -> list[dict[str, Any]]:
    """Fit expanded default parts without writing or ordering anything."""
    groups: dict[tuple[str, str, str | None], list[str]] = defaultdict(list)
    probes: dict[tuple[str, str, str | None], Component] = {}
    for component in design.components:
        if component.prefix == "H":
            continue
        lcsc = component.fields.get("LCSC")
        key = (component.value, component.footprint, lcsc)
        groups[key].append(component.ref or "?")
        probes.setdefault(
            key,
            Component(
                ref=component.ref or "?",
                value=component.value,
                footprint=component.footprint,
                fields=dict(component.fields),
            ),
        )
    rows: list[dict[str, Any]] = []
    for (value, footprint, lcsc), refs in sorted(groups.items(), key=lambda item: item[1][0]):
        probe = probes[(value, footprint, lcsc)]
        part = provider.get_part(lcsc) if lcsc else None
        rows.append(
            {
                "refs": sorted(refs),
                "value": value,
                "footprint": footprint,
                "lcsc": lcsc,
                "part": part,
                "fit": score_fit(probe, part),
                "proposed_only": True,
            }
        )
    return rows
