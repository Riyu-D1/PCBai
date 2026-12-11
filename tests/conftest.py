"""Suite-wide pytest plumbing.

The cross-platform CI jobs run on machines without KiCad. Tests that genuinely
need kicad-cli (netlist export, ERC/DRC, Gerber export) must skip there instead
of failing. Rather than annotating every test by hand, discovery itself skips:
any code path that tries to locate kicad-cli during a test ends the test as
skipped with an accurate reason. Tests that monkeypatch ``KiCadCli.discover``
with a fake are unaffected because their patch replaces this one.

``Skipped`` inherits from ``BaseException``, so the ``except Exception``
hardening in the application never swallows it.

Set ``PCBAI_TEST_SIMULATE_NO_KICAD=1`` to exercise the no-KiCad behaviour on a
machine that has KiCad installed (the simulation covers test skips only; it
does not make KiCad-dependent code work).
"""

import os

import pytest
from pcbai_core.kicad.cli import KiCadCli, KiCadError


def _kicad_cli_available() -> bool:
    if os.environ.get("PCBAI_TEST_SIMULATE_NO_KICAD"):
        return False
    try:
        KiCadCli.discover()
    except KiCadError:
        return False
    return True


def pytest_configure(config: pytest.Config) -> None:
    if _kicad_cli_available():
        return

    def _skipping_discover(cls: type[KiCadCli]) -> KiCadCli:
        pytest.skip("kicad-cli is not installed")

    KiCadCli.discover = classmethod(_skipping_discover)  # type: ignore[assignment]
