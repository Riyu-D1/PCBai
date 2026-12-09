"""BOM extraction and fitting for a design graph."""

from __future__ import annotations

from collections import defaultdict

from pcbai_core.models import BomLine, Component, DesignGraph, FitResult, FitStatus, Part

from .fit import score_fit
from .provider import PartsProvider


def component_for_variant(component: Component, variant: str | None) -> Component:
    """Apply a KiCad assembly variant's component-level BOM overrides."""
    if not variant or variant not in component.variants:
        return component
    override = component.variants[variant]
    fields = dict(component.fields)
    value = component.value
    footprint = component.footprint
    for name, field_value in override.fields.items():
        if name == "Value":
            value = field_value
        elif name == "Footprint":
            footprint = field_value
        elif name != "Reference":
            fields[name] = field_value
    return component.model_copy(
        update={
            "value": value,
            "footprint": footprint,
            "dnp": component.dnp if override.dnp is None else override.dnp,
            "in_bom": component.in_bom if override.in_bom is None else override.in_bom,
            "in_pos": component.in_pos if override.in_pos is None else override.in_pos,
            "fields": fields,
        }
    )


def bom_lines_from_graph(graph: DesignGraph, variant: str | None = None) -> list[BomLine]:
    """Group orderable schematic components into BOM lines.

    DNP and ``in_bom=no`` components are excluded. Lines are keyed by value,
    footprint, and LCSC assignment, matching JLCPCB's BOM grouping model. When
    ``variant`` is supplied, component-level KiCad 10 variant overrides are
    applied before grouping.
    """
    groups: dict[tuple[str, str, str | None], list[Component]] = defaultdict(list)
    for base_comp in sorted(graph.components.values(), key=lambda c: c.ref):
        comp = component_for_variant(base_comp, variant)
        if comp.dnp or not comp.in_bom:
            continue
        groups[(comp.value, comp.footprint, comp.lcsc)].append(comp)
    lines: list[BomLine] = []
    for (value, footprint, lcsc), comps in sorted(groups.items(), key=lambda item: item[1][0].ref):
        lines.append(
            BomLine(
                designators=[c.ref for c in comps],
                value=value,
                footprint=footprint,
                lcsc=lcsc,
                qty=len(comps),
                fit=FitResult(status=FitStatus.unfitted, notes=["not yet fitted"]),
            )
        )
    return lines


def fit_bom(
    graph: DesignGraph,
    provider: PartsProvider,
    boards: int = 1,
    margin: float = 0.2,
    variant: str | None = None,
) -> list[BomLine]:
    """Fit grouped BOM lines against a parts provider.

    ``boards`` and ``margin`` determine the required stock. Supplier data keeps
    its provider provenance; this function never refreshes or invents stock.
    """
    fitted: list[BomLine] = []
    needed_multiple = boards * (1 + margin)
    for line in bom_lines_from_graph(graph, variant=variant):
        part: Part | None = provider.get_part(line.lcsc) if line.lcsc else None
        required = int(line.qty * needed_multiple + 0.999)
        fit = score_fit(_component_probe(line), part)
        if part is not None and part.stock is not None and part.stock < required:
            fit.status = FitStatus.out_of_stock
            fit.notes.append(f"stock {part.stock} is below required {required}")
        fitted.append(line.model_copy(update={"part": part, "fit": fit}))
    return fitted


def alternatives_for_line(
    line: BomLine, provider: PartsProvider, limit: int = 5
) -> list[tuple[Part, FitResult]]:
    """Return fitted alternative parts for one BOM line without applying them."""
    from .fit import find_alternatives

    return find_alternatives(_component_probe(line), provider, limit=limit)


def _component_probe(line: BomLine) -> Component:
    return Component(
        ref=line.designators[0] if line.designators else "?",
        value=line.value,
        footprint=line.footprint,
        fields={"LCSC": line.lcsc or ""},
    )
