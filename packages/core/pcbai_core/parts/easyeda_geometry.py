"""EasyEDA package geometry verification.

Uses the same unofficial, keyless component endpoint as easyeda2kicad:
``https://easyeda.com/api/products/{lcsc}/components``. Responses are cached
under ``~/.cache/pcbai/easyeda`` so repeat checks do not hit the service.
The endpoint and CAD data belong to JLCEDA/EasyEDA; use is unofficial and
subject to their library attribution terms.
"""

from __future__ import annotations

import gzip
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pcbai_core.gen.symbols import SymbolError, load_footprint
from pcbai_core.kicad.sexpr import children, first_child, parse_file

EASYEDA_COMPONENT_ENDPOINT = "https://easyeda.com/api/products/{lcsc}/components"
EASYEDA_UNITS_PER_MM = 3.937007874
DEFAULT_CACHE_DIR = Path("~/.cache/pcbai/easyeda")
CACHE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60
MIN_REQUEST_INTERVAL_SECONDS = 1.0

_last_request_at = 0.0


class EasyEdaGeometryError(RuntimeError):
    pass


@dataclass(frozen=True)
class EasyEdaPad:
    number: str
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    rotation: float


@dataclass(frozen=True)
class EasyEdaPackage:
    lcsc: str
    pads: tuple[EasyEdaPad, ...]
    fetched_at: str
    cached: bool
    source_url: str
    attribution: str = "JLCEDA/EasyEDA Official Library (https://lceda.cn/ and https://easyeda.com)"


@dataclass(frozen=True)
class GeometryComparison:
    lcsc: str
    footprint: str
    status: str
    kicad_pad_instances: int | None = None
    kicad_unique_pin_count: int | None = None
    kicad_terminal_count: int | None = None
    easyeda_pad_instances: int | None = None
    easyeda_unique_pin_count: int | None = None
    easyeda_terminal_count: int | None = None
    kicad_pitches_mm: list[float] = field(default_factory=list)
    easyeda_pitches_mm: list[float] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    source_url: str = ""
    fetched_at: str = ""
    cached: bool = False
    attribution: str = ""


def cache_path_for(lcsc: str, cache_dir: str | Path = DEFAULT_CACHE_DIR) -> Path:
    code = lcsc.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]+", code):
        raise ValueError(f"invalid LCSC code for cache lookup: {lcsc!r}")
    return Path(cache_dir).expanduser() / f"{code}.json"


def _http_get_json(url: str) -> dict[str, Any]:
    global _last_request_at
    wait = MIN_REQUEST_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    headers = {
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://easyeda.com/",
    }
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15, context=ssl.create_default_context()) as response:
            raw = response.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise EasyEdaGeometryError(f"EasyEDA component request failed: {exc}") from exc
    finally:
        _last_request_at = time.monotonic()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EasyEdaGeometryError("EasyEDA component endpoint returned invalid JSON") from exc
    if not isinstance(data, dict) or data.get("success") is False:
        raise EasyEdaGeometryError("EasyEDA component endpoint returned an unsuccessful response")
    result = data.get("result", data)
    if not isinstance(result, dict):
        raise EasyEdaGeometryError("EasyEDA component endpoint returned no component result")
    return result


def fetch_easyeda_component(
    lcsc: str,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    refresh: bool = False,
    fetcher: Any | None = None,
) -> tuple[dict[str, Any], str, bool]:
    """Fetch one component response, using PCBai's persistent JSON cache."""
    lcsc = lcsc.strip().upper()
    path = cache_path_for(lcsc, cache_dir)
    if path.exists() and not refresh:
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
            fetched_at = str(envelope.get("fetched_at", ""))
            age = time.time() - path.stat().st_mtime
            if age <= CACHE_MAX_AGE_SECONDS and isinstance(envelope.get("response"), dict):
                return envelope["response"], fetched_at, True
        except (OSError, json.JSONDecodeError):
            pass
    result = fetcher(lcsc) if fetcher is not None else _http_get_json(EASYEDA_COMPONENT_ENDPOINT.format(lcsc=lcsc))
    fetched_at = datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "provider": "EasyEDA public component endpoint (unofficial)",
                "endpoint": EASYEDA_COMPONENT_ENDPOINT,
                "attribution": "JLCEDA/EasyEDA Official Library: https://lceda.cn/ and https://easyeda.com",
                "fetched_at": fetched_at,
                "response": result,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return result, fetched_at, False


def _load_board_footprint_pads(board_path: str | Path, footprint_name: str) -> list[EasyEdaPad]:
    """Read embedded footprint pad centres from the actual board file."""
    root_node = parse_file(board_path)[0]
    if not isinstance(root_node, list):
        raise SymbolError(f"board {board_path} is empty")
    for footprint_node in children(root_node, "footprint"):
        if len(footprint_node) < 2:
            continue
        board_name = str(footprint_node[1]).split(":")[-1]
        if board_name != footprint_name:
            continue
        pads: list[EasyEdaPad] = []
        for pad in children(footprint_node, "pad"):
            at = first_child(pad, "at")
            if len(pad) < 2:
                continue
            size = first_child(pad, "size")
            try:
                x = float(str(at[1])) if at and len(at) > 2 else 0.0
                y = float(str(at[2])) if at and len(at) > 2 else 0.0
                rotation = float(str(at[3])) if at and len(at) > 3 else 0.0
                width = float(str(size[1])) if size and len(size) > 2 else 0.0
                height = float(str(size[2])) if size and len(size) > 2 else 0.0
            except (TypeError, ValueError):
                continue
            pads.append(EasyEdaPad(number=str(pad[1]), x_mm=x, y_mm=y, width_mm=width, height_mm=height, rotation=rotation))
        if pads:
            return pads
    raise SymbolError(f"footprint {footprint_name} was not found with pads in board {board_path}")


def _to_mm(value: str) -> float:
    return float(value) / EASYEDA_UNITS_PER_MM


def parse_easyeda_pads(component: dict[str, Any], lcsc: str, fetched_at: str = "", cached: bool = False) -> EasyEdaPackage:
    package_detail = component.get("packageDetail") or {}
    data_str = package_detail.get("dataStr") or {}
    shapes = data_str.get("shape") or []
    pads: list[EasyEdaPad] = []
    for shape in shapes:
        if not isinstance(shape, str) or not shape.startswith("PAD~"):
            continue
        fields = shape.split("~")
        if len(fields) < 9:
            continue
        try:
            pads.append(
                EasyEdaPad(
                    number=fields[8],
                    x_mm=_to_mm(fields[2]),
                    y_mm=_to_mm(fields[3]),
                    width_mm=_to_mm(fields[4]),
                    height_mm=_to_mm(fields[5]),
                    rotation=float(fields[9]) if len(fields) > 9 and fields[9] else 0.0,
                )
            )
        except (TypeError, ValueError):
            continue
    return EasyEdaPackage(
        lcsc=lcsc.upper(),
        pads=tuple(pads),
        fetched_at=fetched_at,
        cached=cached,
        source_url=EASYEDA_COMPONENT_ENDPOINT.format(lcsc=lcsc.upper()),
    )


def _terminal_count_for_easyeda(pads: tuple[EasyEdaPad, ...]) -> int:
    total = 0
    for pad in pads:
        # EasyEDA sometimes combines mirrored USB-C pins in names such as
        # "A1-B12". For geometry comparison those are two physical terminals.
        total += max(1, len([part for part in pad.number.split("-") if part]))
    return total


def _axis_pitches(points: list[tuple[float, float]], max_results: int = 4) -> list[float]:
    distances: Counter[float] = Counter()
    for index, (x1, y1) in enumerate(points):
        for x2, y2 in points[index + 1 :]:
            if abs(y1 - y2) <= 0.03 and abs(x1 - x2) > 0.03:
                distances[round(abs(x1 - x2), 2)] += 1
            if abs(x1 - x2) <= 0.03 and abs(y1 - y2) > 0.03:
                distances[round(abs(y1 - y2), 2)] += 1
    return [value for value, _count in distances.most_common(max_results)]


def compare_package_geometry(
    lcsc: str,
    footprint: str,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    refresh: bool = False,
    fetcher: Any | None = None,
    board_path: str | Path | None = None,
) -> GeometryComparison:
    """Compare a project's KiCad footprint with EasyEDA's JLC package geometry.

    The result is evidence, not proof: library authors model duplicated thermal
    and shield pads differently, so mismatches are for human review rather than
    automatic rejection.
    """
    footprint_name = footprint.split(":")[-1]
    try:
        component, fetched_at, cached = fetch_easyeda_component(lcsc, cache_dir, refresh=refresh, fetcher=fetcher)
    except EasyEdaGeometryError as exc:
        return GeometryComparison(
            lcsc=lcsc.upper(),
            footprint=footprint_name,
            status="unavailable",
            notes=[str(exc)],
            source_url=EASYEDA_COMPONENT_ENDPOINT.format(lcsc=lcsc.upper()),
        )
    package = parse_easyeda_pads(component, lcsc, fetched_at=fetched_at, cached=cached)
    if not package.pads:
        return GeometryComparison(
            lcsc=lcsc.upper(),
            footprint=footprint_name,
            status="unavailable",
            notes=["EasyEDA response contains no package PAD geometry"],
            source_url=package.source_url,
            fetched_at=package.fetched_at,
            cached=package.cached,
            attribution=package.attribution,
        )
    try:
        if board_path is not None:
            kicad_pads = _load_board_footprint_pads(board_path, footprint_name)
        else:
            kicad = load_footprint(footprint_name)
            kicad_pads = [EasyEdaPad(number=pad.number, x_mm=pad.x, y_mm=pad.y, width_mm=pad.width, height_mm=pad.height, rotation=pad.rotation) for pad in kicad.pads]
    except (SymbolError, OSError) as exc:
        return GeometryComparison(
            lcsc=lcsc.upper(),
            footprint=footprint_name,
            status="unavailable",
            easyeda_pad_instances=len(package.pads),
            easyeda_unique_pin_count=len({pad.number for pad in package.pads}),
            easyeda_terminal_count=_terminal_count_for_easyeda(package.pads),
            notes=[str(exc)],
            source_url=package.source_url,
            fetched_at=package.fetched_at,
            cached=package.cached,
            attribution=package.attribution,
        )

    kicad_electrical = [pad for pad in kicad_pads if pad.number]
    kicad_terminal_count = len(kicad_electrical)
    kicad_unique = len({pad.number for pad in kicad_electrical})
    easy_unique = len({pad.number for pad in package.pads})
    easy_terminal = _terminal_count_for_easyeda(package.pads)
    kicad_pitches = _axis_pitches([(pad.x_mm, pad.y_mm) for pad in kicad_electrical])
    easy_pitches = _axis_pitches([(pad.x_mm, pad.y_mm) for pad in package.pads])
    pin_count_matches = kicad_unique == easy_unique or kicad_terminal_count == easy_terminal or len(kicad_pads) == len(package.pads)
    pitch_matches = not kicad_pitches or not easy_pitches or any(
        abs(kicad_pitch - easy_pitch) <= 0.35 for kicad_pitch in kicad_pitches for easy_pitch in easy_pitches
    )
    notes: list[str] = []
    if not pin_count_matches:
        notes.append(
            f"pin count differs: KiCad {kicad_unique} unique/{kicad_terminal_count} terminals, "
            f"EasyEDA {easy_unique} unique/{easy_terminal} terminals"
        )
    if not pitch_matches:
        notes.append(
            f"no common dominant pad pitch: KiCad {kicad_pitches}, EasyEDA {easy_pitches}; verify package manually"
        )
    status = "match" if pin_count_matches and pitch_matches else ("mismatch" if not pin_count_matches else "review")
    return GeometryComparison(
        lcsc=lcsc.upper(),
        footprint=footprint_name,
        status=status,
        kicad_pad_instances=len(kicad_pads),
        kicad_unique_pin_count=kicad_unique,
        kicad_terminal_count=kicad_terminal_count,
        easyeda_pad_instances=len(package.pads),
        easyeda_unique_pin_count=easy_unique,
        easyeda_terminal_count=easy_terminal,
        kicad_pitches_mm=kicad_pitches,
        easyeda_pitches_mm=easy_pitches,
        notes=notes,
        source_url=package.source_url,
        fetched_at=package.fetched_at,
        cached=package.cached,
        attribution=package.attribution,
    )
