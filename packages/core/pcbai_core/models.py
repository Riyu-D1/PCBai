"""Shared pydantic data model for PCBai.

The model is deliberately explicit: MCP/CLI/web outputs are JSON versions of
these classes rather than ad-hoc dictionaries.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


class PCBaiModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=False)


class Severity(str, Enum):
    error = "error"
    warning = "warning"
    info = "info"


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class FindingSource(str, Enum):
    kicad_drc = "kicad_drc"
    kicad_erc = "kicad_erc"
    pcbai = "pcbai"


class Location(PCBaiModel):
    ref: str | None = None
    net: str | None = None
    x: float | None = None
    y: float | None = None
    layer: str | None = None


class Evidence(PCBaiModel):
    kind: str
    uri_or_text: str


class Finding(PCBaiModel):
    id: str = Field(default_factory=lambda: new_id("find"))
    severity: Severity
    rule: str
    message: str
    location: Location = Field(default_factory=Location)
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: Confidence = Confidence.high
    fix_hint: str | None = None
    source: FindingSource = FindingSource.pcbai


class Summary(PCBaiModel):
    errors: int = 0
    warnings: int = 0
    infos: int = 0
    findings: list[Finding] = Field(default_factory=list)

    @classmethod
    def from_findings(cls, findings: list[Finding]) -> Summary:
        return cls(
            errors=sum(1 for f in findings if f.severity == Severity.error),
            warnings=sum(1 for f in findings if f.severity == Severity.warning),
            infos=sum(1 for f in findings if f.severity == Severity.info),
            findings=findings,
        )


class LibraryType(str, Enum):
    basic = "Basic"
    preferred = "Preferred"
    extended = "Extended"
    unknown = "Unknown"


class PriceTier(PCBaiModel):
    qty: int
    usd: float
    end_qty: int | None = None


class PartSource(PCBaiModel):
    provider: str
    fetched_at: datetime
    url: str | None = None
    snapshot_date: str | None = None
    fixture: bool = False


class Part(PCBaiModel):
    lcsc: str
    mpn: str = ""
    manufacturer: str = ""
    description: str = ""
    package: str = ""
    category: str = ""
    library_type: LibraryType = LibraryType.unknown
    stock: int | None = None
    price_tiers: list[PriceTier] = Field(default_factory=list)
    datasheet_url: str | None = None
    pin_count: int | None = None
    source: PartSource


class FitStatus(str, Enum):
    fitted = "fitted"
    unfitted = "unfitted"
    mismatch = "mismatch"
    out_of_stock = "out_of_stock"
    dnp = "dnp"


class FitResult(PCBaiModel):
    status: FitStatus
    package_match: bool | None = None
    pin_count_match: bool | None = None
    rotation_correction_deg: float | None = None
    offset_mm: tuple[float, float] | None = None
    notes: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class BomLine(PCBaiModel):
    designators: list[str]
    value: str
    footprint: str
    lcsc: str | None = None
    qty: int
    part: Part | None = None
    fit: FitResult
    alternatives: list[Part] = Field(default_factory=list)


class ComponentVariant(PCBaiModel):
    """KiCad 10 per-instance assembly-variant overrides."""

    dnp: bool | None = None
    in_bom: bool | None = None
    in_pos: bool | None = None
    fields: dict[str, str] = Field(default_factory=dict)


class Component(PCBaiModel):
    ref: str
    value: str = ""
    lib_id: str = ""
    footprint: str = ""
    schematic_footprint: str | None = None
    dnp: bool = False
    in_bom: bool = True
    in_pos: bool = True
    fields: dict[str, str] = Field(default_factory=dict)
    variants: dict[str, ComponentVariant] = Field(default_factory=dict)
    sch_uuid: str | None = None
    pcb_uuid: str | None = None

    @property
    def lcsc(self) -> str | None:
        for key in ("LCSC", "LCSC Part #", "LCSC Part"):
            value = self.fields.get(key)
            if value:
                return value
        return None


class Pin(PCBaiModel):
    component_ref: str
    number: str
    name: str = ""
    net: str | None = None
    pad_uuid: str | None = None
    position_mm: tuple[float, float] | None = None
    layer: str | None = None


class Net(PCBaiModel):
    name: str
    pins: list[Pin] = Field(default_factory=list)
    netclass: str | None = None


class Placement(PCBaiModel):
    ref: str
    x_mm: float
    y_mm: float
    rotation_deg: float = 0.0
    side: Literal["Top", "Bottom"] = "Top"
    courtyard_bbox: tuple[float, float, float, float] | None = None
    pads_centroid: tuple[float, float] | None = None


class DesignGraph(PCBaiModel):
    components: dict[str, Component] = Field(default_factory=dict)
    nets: dict[str, Net] = Field(default_factory=dict)
    placements: dict[str, Placement] = Field(default_factory=dict)
    source_files: list[str] = Field(default_factory=list)


class Project(PCBaiModel):
    path: Path
    name: str
    kicad_version: int | None = None
    sch_path: Path
    pcb_path: Path
    pro_path: Path
    pcbai_yaml: dict[str, Any] = Field(default_factory=dict)


class CommandActor(PCBaiModel):
    kind: Literal["human", "agent"] = "agent"
    role: str | None = None
    name: str | None = None

    def label(self) -> str:
        if self.kind == "human":
            return "human"
        return f"agent:{self.role or 'unknown'}"


class Command(PCBaiModel):
    id: str = Field(default_factory=lambda: new_id("cmd"))
    type: str
    params: dict[str, Any] = Field(default_factory=dict)
    inverse: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=utcnow)
    actor: str = "agent:unknown"


class JournalEntry(PCBaiModel):
    command: Command
    applied_at: datetime = Field(default_factory=utcnow)
    result: str = "ok"
    message: str | None = None


class ValidationReport(PCBaiModel):
    project: str
    generated_at: datetime = Field(default_factory=utcnow)
    findings: list[Finding] = Field(default_factory=list)

    @property
    def errors(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.error)


class ArtifactSet(PCBaiModel):
    gerbers_zip: str | None = None
    bom_csv: str | None = None
    cpl_csv: str | None = None
    manifest: str | None = None


class CostEstimate(PCBaiModel):
    qty: int
    usd: float | None = None
    source: str


class GateStatus(str, Enum):
    blocked = "blocked"
    ready_for_signoff = "ready_for_signoff"
    signed_off = "signed_off"


class RoutingMetrics(PCBaiModel):
    vias: int = 0
    segments: int = 0
    track_length_mm: float = 0.0
    longest_net: str = ""
    longest_net_length_mm: float = 0.0
    nets_on_both_layers: int = 0
    unrouted_items: int = 0


class OrientationCheck(PCBaiModel):
    designators: list[str]
    footprint: str
    correction_degrees: float | None = None
    correction_status: str = "none"  # verified | community | none
    source: str = ""
    verified_by: str = ""
    verified_at: str = ""
    visual_check_required: bool = True


class GateReport(PCBaiModel):
    project: str
    generated_at: datetime = Field(default_factory=utcnow)
    kicad_version: str | None = None
    erc: Summary = Field(default_factory=Summary)
    drc: Summary = Field(default_factory=Summary)
    parity: Summary = Field(default_factory=Summary)
    routing: RoutingMetrics = Field(default_factory=RoutingMetrics)
    dfm: list[Finding] = Field(default_factory=list)
    orderability: list[Finding] = Field(default_factory=list)
    orientation_checks: list[OrientationCheck] = Field(default_factory=list)
    bom: list[BomLine] = Field(default_factory=list)
    unfitted: list[BomLine] = Field(default_factory=list)
    stock_ok: bool = False
    extended_part_count: int = 0
    boards: int = 1
    margin: float = 0.0
    estimated_parts_cost: CostEstimate | None = None
    artifacts: ArtifactSet = Field(default_factory=ArtifactSet)
    source_file_sha256: dict[str, str] = Field(default_factory=dict)
    blocking: list[Finding] = Field(default_factory=list)
    status: GateStatus = GateStatus.blocked


class SpecValidation(PCBaiModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)


class FabReviewFinding(PCBaiModel):
    ref: str | None = None
    refs: list[str] = Field(default_factory=list)
    severity: Severity = Severity.info
    rule: str | None = None
    message: str
    evidence: list[Evidence] = Field(default_factory=list)
    proposed_action: str | None = None


class RouterResult(PCBaiModel):
    ok: bool
    router: str
    routed_nets: list[str] = Field(default_factory=list)
    unrouted_nets: list[str] = Field(default_factory=list)
    message: str = ""
