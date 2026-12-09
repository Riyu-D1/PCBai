"""Package-name normalization and aliasing."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

_FALLBACK_ALIASES = {
    "0402": "0402",
    "0603": "0603",
    "0805": "0805",
    "1206": "1206",
    "sot-23": "SOT-23",
    "sot23": "SOT-23",
    "sot-23-3": "SOT-23",
    "qfn-32": "QFN-32",
    "qfn32": "QFN-32",
    "lqfp-48": "LQFP-48",
    "lqfp48": "LQFP-48",
    "soic-8": "SOIC-8",
    "soic8": "SOIC-8",
    "sot-223-3": "SOT-223",
    "sot-223-3-tabpin2": "SOT-223",
    "sot-23-6": "SOT-23-6",
    "sot-23-6l": "SOT-23-6",
    "esp32-s3-wroom-1": "SMD-25.5x18mm",
    "smd,25.5x18mm": "SMD-25.5x18mm",
    "sw-push-1p1t-no-ck-kmr2": "KMR2-SMD-4.6x2.8mm",
    "smd,4.6x2.8mm": "KMR2-SMD-4.6x2.8mm",
    "tssop-20": "TSSOP-20",
}


def _strip_kicad_prefix(value: str) -> str:
    value = value.strip()
    if ":" in value:
        value = value.split(":", 1)[1]
    # KiCad names commonly look like Resistor_SMD:R_0603_1608Metric.
    # Prefer the leading JLC-style imperial code over the trailing metric size.
    parts = value.split("_")
    for token in parts:
        cleaned = re.sub(r"(?i)(metric|imperial)$", "", token).strip("_")
        if re.fullmatch(
            r"(?i)[CRLD]?\d{4}|SOT-?\d+.*|QFN-?\d+.*|LQFP-?\d+.*|SOIC-?\d+.*|TSSOP-?\d+.*", cleaned
        ):
            return cleaned
    return value


def load_aliases(path: str | Path | None = None) -> dict[str, str]:
    aliases = dict(_FALLBACK_ALIASES)
    candidate = Path(path) if path else Path("rules/package_aliases.yaml")
    if candidate.exists():
        data = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
        raw = data.get("aliases", data) if isinstance(data, dict) else {}
        for key, val in raw.items():
            if isinstance(val, list):
                canonical = str(key)
                aliases[_alias_key(str(key))] = canonical
                for item in val:
                    aliases[_alias_key(str(item))] = canonical
            else:
                aliases[_alias_key(str(key))] = str(val)
    return aliases


def _alias_key(value: str) -> str:
    return re.sub(r"[\s_]+", "-", value.strip()).lower()


def normalize_package(package: str, aliases: dict[str, str] | None = None) -> str:
    aliases = aliases or load_aliases()
    base = _strip_kicad_prefix(package)
    key = _alias_key(base)
    compact = key.replace("-", "")
    aliased = aliases.get(key) or aliases.get(compact)
    if aliased:
        return aliased
    return base.upper() if re.fullmatch(r"[CRLD]?\d{4}", base, re.I) else base


def packages_match(
    kicad_footprint: str, supplier_package: str, aliases: dict[str, str] | None = None
) -> bool | None:
    """Compare package names, returning None when supplier data is too generic.

    Bouni snapshot rows often say only ``SMD`` or ``Plugin,P=2.54mm``. Treating
    those as mismatches would falsely block correct parts; treating them as
    matches would be dishonest, so callers receive ``None`` for "unknown".
    """
    supplier = supplier_package.strip()
    if supplier.lower() == "smd" or supplier.lower().startswith("plugin,"):
        return None
    return (
        normalize_package(kicad_footprint, aliases).lower()
        == normalize_package(supplier_package, aliases).lower()
    )
