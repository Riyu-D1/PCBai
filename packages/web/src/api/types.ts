// TypeScript mirrors of the pydantic models in packages/core/pcbai_core/models.py.
// These are the JSON shapes the FastAPI server returns.

export type Severity = "error" | "warning" | "info";
export type Confidence = "high" | "medium" | "low";
export type FindingSource = "kicad_drc" | "kicad_erc" | "pcbai";

export interface Location {
  ref: string | null;
  net: string | null;
  x: number | null;
  y: number | null;
  layer: string | null;
}

export interface Evidence {
  kind: string;
  uri_or_text: string;
}

export interface Finding {
  id: string;
  severity: Severity;
  rule: string;
  message: string;
  location: Location;
  evidence: Evidence[];
  confidence: Confidence;
  fix_hint: string | null;
  source: FindingSource;
}

export interface Summary {
  errors: number;
  warnings: number;
  infos: number;
  findings: Finding[];
}

export type LibraryType = "Basic" | "Preferred" | "Extended" | "Unknown";

export interface PriceTier {
  qty: number;
  usd: number;
}

export interface PartSource {
  provider: string;
  fetched_at: string;
  url: string | null;
  snapshot_date: string | null;
  fixture: boolean;
}

export interface Part {
  lcsc: string;
  mpn: string;
  manufacturer: string;
  description: string;
  package: string;
  category: string;
  library_type: LibraryType;
  stock: number | null;
  price_tiers: PriceTier[];
  datasheet_url: string | null;
  pin_count: number | null;
  source: PartSource;
}

export type FitStatus =
  | "fitted"
  | "unfitted"
  | "mismatch"
  | "out_of_stock"
  | "dnp";

export interface FitResult {
  status: FitStatus;
  package_match: boolean | null;
  pin_count_match: boolean | null;
  rotation_correction_deg: number | null;
  offset_mm: [number, number] | null;
  notes: string[];
  evidence: Evidence[];
}

export interface BomLine {
  designators: string[];
  value: string;
  footprint: string;
  lcsc: string | null;
  qty: number;
  part: Part | null;
  fit: FitResult;
}

export interface Component {
  ref: string;
  value: string;
  lib_id: string;
  footprint: string;
  schematic_footprint?: string | null;
  dnp: boolean;
  in_bom: boolean;
  in_pos: boolean;
  fields: Record<string, string>;
  sch_uuid: string | null;
  pcb_uuid: string | null;
}

export interface Pin {
  component_ref: string;
  number: string;
  name: string;
  net: string | null;
  pad_uuid: string | null;
  position_mm: [number, number] | null;
  layer: string | null;
}

export interface Net {
  name: string;
  pins: Pin[];
  netclass: string | null;
}

export interface Placement {
  ref: string;
  x_mm: number;
  y_mm: number;
  rotation_deg: number;
  side: "Top" | "Bottom";
  courtyard_bbox: [number, number, number, number] | null;
  pads_centroid: [number, number] | null;
}

export interface DesignGraph {
  components: Record<string, Component>;
  nets: Record<string, Net>;
  placements: Record<string, Placement>;
  source_files: string[];
}

export interface FootprintModelEntry {
  path: string;
  resolved: string;
  exists: boolean;
}

export interface FootprintModelReport {
  ref: string;
  models: FootprintModelEntry[];
  missing: boolean;
}

export interface Project {
  id?: string;
  path: string;
  name: string;
  kicad_version: number | null;
  git?: { present: boolean; branch: string | null; dirty: boolean | null };
  sch_path: string;
  pcb_path: string;
  pro_path: string;
  pcbai_yaml: Record<string, unknown>;
  modified_at?: string | null;
  gate_status?: string | null;
  gate_generated_at?: string | null;
}

export interface EnvironmentStatus {
  kicad: { available: boolean; path: string | null; version: string | null; message?: string };
  parts_snapshot: { available: boolean; snapshot_date: string | null; row_count: number | null; note: string };
  mcp: { available: boolean; path: string | null; tool_count?: number | null; message?: string };
  jlc_open_api: { configured: boolean };
}

export interface Command {
  id: string;
  type: string;
  params: Record<string, unknown>;
  inverse?: Record<string, unknown> | null;
  created_at: string;
  actor: string;
}

export interface JournalEntry {
  command: Command;
  applied_at: string;
  result: string;
  message: string | null;
}

export interface ValidationReport {
  project: string;
  generated_at: string;
  findings: Finding[];
}

export interface ArtifactSet {
  gerbers_zip: string | null;
  bom_csv: string | null;
  cpl_csv: string | null;
  manifest: string | null;
}

export interface CostEstimate {
  qty: number;
  usd: number | null;
  source: string;
}

export type GateStatus = "blocked" | "ready_for_signoff" | "signed_off";

export interface OrientationCheck {
  designators: string[];
  footprint: string;
  correction_degrees: number | null;
  correction_status: "verified" | "community" | "none";
  source: string;
  verified_by: string;
  verified_at: string;
  visual_check_required: boolean;
}

export interface GateReport {
  project: string;
  generated_at: string;
  kicad_version: string | null;
  erc: Summary;
  drc: Summary;
  parity: Summary;
  dfm: Finding[];
  orderability: Finding[];
  orientation_checks: OrientationCheck[];
  bom: BomLine[];
  unfitted: BomLine[];
  stock_ok: boolean;
  extended_part_count: number;
  estimated_parts_cost: CostEstimate | null;
  artifacts: ArtifactSet;
  blocking: Finding[];
  status: GateStatus;
}

export interface SnapshotStatus {
  configured: boolean;
  path: string | null;
  snapshot_date: string | null;
  published_at: string | null;
  fetched_at: string | null;
  row_count: number | null;
  sha256: string | null;
  size_bytes: number | null;
  url: string | null;
  age_days: number | null;
  stale: boolean;
  refresh_command: string;
}

export interface FabReviewFinding {
  ref: string | null;
  severity: Severity;
  message: string;
  evidence: Evidence[];
  proposed_action: string | null;
}

export interface SettingsStatus {
  edition: string;
  features: Array<{ key: string; title: string; edition: string; enabled: boolean }>;
  kicad: { available: boolean; path: string | null; version: string | null; error: string | null };
  parts_snapshot: SnapshotStatus;
  jlc_api: { app_id: boolean; access_key: boolean; secret_key: boolean; configured: boolean };
  llm: { configured: boolean; base_url: string | null; model: string | null };
  telemetry: { enabled: boolean; mode: string };
}
