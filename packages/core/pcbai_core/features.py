"""Product-edition feature registry.

No feature is gated in the community implementation. This module is the single
source of truth so the CLI, API, and web Settings screen cannot diverge.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class FeatureDefinition:
    key: str
    title: str
    edition: str
    enabled: bool


EDITION = "community"
FEATURES: tuple[FeatureDefinition, ...] = ()


def product_edition() -> str:
    return EDITION


def feature_registry() -> list[dict[str, Any]]:
    return [asdict(feature) for feature in FEATURES]
