"""Generation pipeline: versioned Spec -> deterministic KiCad project.

PCBai never asks an LLM to emit S-expressions. The host agent writes a Spec;
everything from Spec to files is deterministic and tested here.
"""

from .blocks import GENERATORS, block_ports, expand_block
from .expand import ExpandedDesign, expand_spec
from .pipeline import GenerateResult, generate
from .spec import SPEC_VERSION, validate_spec, validate_spec_text

__all__ = [
    "GENERATORS",
    "SPEC_VERSION",
    "ExpandedDesign",
    "GenerateResult",
    "block_ports",
    "expand_block",
    "expand_spec",
    "generate",
    "validate_spec",
    "validate_spec_text",
]
