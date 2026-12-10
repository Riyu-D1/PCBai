"""Deterministic block library expansion.

Every block type expands to a fixed set of components and pin connections.
Pin endpoints are expressed as one of:

* ``("power", "GND" | "+5V" | "+3V3")`` — tied straight to a power net
* ``("port", "<name>")`` — exposed as ``<block-id>.<name>`` for spec connections
* ``("net", "<name>")`` — internal net local to the block instance

No randomness, no LLM involvement: the same spec always produces the same design.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

POWER_NETS = ("GND", "+5V", "+3V3")

Endpoint = tuple[Literal["power", "port", "net"], str]

# lib symbols / footprints (vendored)
SYM = {
    "r": "pcbai:R",
    "c": "pcbai:C",
    "led": "pcbai:LED",
    "sw": "pcbai:SW_Push",
    "esp32": "pcbai:ESP32-S3-WROOM-1",
    "ams1117": "pcbai:LDO_3pin",
    "usbc": "pcbai:USB_C_Receptacle_USB2.0_16P",
    "esd": "pcbai:ESD_Array_4CH",
    "mh": "pcbai:MountingHole",
}

FP = {
    "r0603": "R_0603_1608Metric",
    "c0603": "C_0603_1608Metric",
    "led0603": "LED_0603_1608Metric",
    "sot223": "SOT-223-3_TabPin2",
    "sot23_6": "SOT-23-6",
    "esp32": "ESP32-S3-WROOM-1",
    "usbc": "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
    "sw": "SW_Push_1P1T_NO_CK_KMR2",
    "mh": "MountingHole_3.2mm_M3",
}

# Default orderable parts selected from the public Bouni/JLCPCB current-parts
# snapshot downloaded on 2026-12-09. They are defaults, not hardware validation.
RESISTOR_PARTS = {
    "330": ("C23138", "0603WAF3300T5E"),
    "1k": ("C21190", "0603WAF1001T5E"),
    "4.7k": ("C23162", "0603WAF4701T5E"),
    "5.1k": ("C23186", "0603WAF5101T5E"),
    "10k": ("C25804", "0603WAF1002T5E"),
}
CAPACITOR_PARTS = {
    "100nF": ("C14663", "CC0603KRX7R9BB104"),
    "1uF": ("C15849", "CL10A105KB8NNNC"),
    "10uF": ("C19702", "CL10A106KP8NNNC"),
}
LED_PARTS = {
    "red": ("C2286", "KT-0603R"),
    "green": ("C2289", "KT-0603YG"),
}
HEADER_PARTS = {
    6: ("C37208", "2.54-1x6PStraight pin"),
    15: ("C725947", "X6511WV-15H-C60D30"),
    16: ("C725948", "X6511WV-16H-C60D30"),
}


def part_fields(lcsc: str | None = None, mpn: str | None = None) -> dict[str, str]:
    return {"LCSC": lcsc or "", "MPN": mpn or ""}


def resistor_part_fields(value: str) -> dict[str, str]:
    lcsc, mpn = RESISTOR_PARTS.get(value, ("", ""))
    return part_fields(lcsc, mpn)


def capacitor_part_fields(value: str) -> dict[str, str]:
    lcsc, mpn = CAPACITOR_PARTS.get(value, ("", ""))
    return part_fields(lcsc, mpn)


def conn_lib_id(n_pins: int) -> str:
    return f"pcbai:Conn_01x{n_pins:02d}_Pin"


def conn_fp(n_pins: int) -> str:
    return f"PinHeader_1x{n_pins:02d}_P2.54mm_Vertical"


@dataclass
class GenComponent:
    prefix: str  # ref prefix, e.g. "R" — final refs assigned at expansion
    lib_id: str
    value: str
    footprint: str
    block_id: str
    fields: dict[str, str] = field(default_factory=dict)
    placement: str = "free"  # edge_left | edge_right | edge_bottom | center | near_module | free
    ref: str = ""  # filled in during expansion
    dnp: bool = False


@dataclass
class PinConn:
    component: int  # index into the block's component list
    pin: str
    endpoint: Endpoint


@dataclass
class BlockExpansion:
    block_id: str
    block_type: str
    components: list[GenComponent]
    conns: list[PinConn]
    ports: dict[str, list[tuple[int, str]]]  # port name -> [(component index, pin)]
    warnings: list[str] = field(default_factory=list)


def _comp(
    prefix: str,
    lib_id: str,
    value: str,
    footprint: str,
    block_id: str,
    placement: str = "free",
    *,
    dnp: bool = False,
    fields: dict[str, str] | None = None,
    **extra_fields: str,
) -> GenComponent:
    return GenComponent(
        prefix=prefix,
        lib_id=lib_id,
        value=value,
        footprint=footprint,
        block_id=block_id,
        fields={k: v for k, v in {**(fields or {}), **extra_fields}.items() if v},
        placement=placement,
        dnp=dnp,
    )


# ---------------------------------------------------------------------------
# individual block generators


def _usbc_sink_5v(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("J", SYM["usbc"], "USB_C_Receptacle", FP["usbc"], bid, placement="edge_bottom",
              Datasheet="https://www.usb.org/document-library/usb-type-cr-cable-and-connector-specification-release-2-4", fields=part_fields("C5184243", "USB4105-GF-A-120")),
        _comp("R", SYM["r"], "5.1k", FP["r0603"], bid, fields=resistor_part_fields("5.1k")),
        _comp("R", SYM["r"], "5.1k", FP["r0603"], bid, fields=resistor_part_fields("5.1k")),
        _comp("U", SYM["esd"], "ESD_Array_4CH", FP["sot23_6"], bid, fields=part_fields("C7420376", "SRV05-4")),
    ]
    j, r1, r2, esd = 0, 1, 2, 3
    conns: list[PinConn] = []
    for pin in ("A1", "A12", "B1", "B12", "SH"):
        conns.append(PinConn(j, pin, ("power", "GND")))
    for pin in ("A4", "A9", "B4", "B9"):
        conns.append(PinConn(j, pin, ("power", "+5V")))
    conns += [
        PinConn(j, "A5", ("net", "cc1")),
        PinConn(j, "B5", ("net", "cc2")),
        PinConn(r1, "1", ("net", "cc1")),
        PinConn(r1, "2", ("power", "GND")),
        PinConn(r2, "1", ("net", "cc2")),
        PinConn(r2, "2", ("power", "GND")),
        PinConn(j, "A6", ("net", "dp")),
        PinConn(j, "B6", ("net", "dp")),
        PinConn(j, "A7", ("net", "dm")),
        PinConn(j, "B7", ("net", "dm")),
        # USBLC6-compatible 4-channel arrangement also used by SRV05-4:
        # pins 1/3/4/6 are interchangeable I/O, pin 2 is GND, pin 5 is VBUS.
        # Put D- on the upper I/O and D+ on the lower I/O so schematic wires
        # follow the USB-C connector row order instead of crossing.
        PinConn(esd, "1", ("net", "dm")),
        PinConn(esd, "3", ("net", "dp")),
        PinConn(esd, "2", ("power", "GND")),
        PinConn(esd, "5", ("power", "+5V")),
    ]
    ports = {
        "VBUS": [(j, "A4")],
        "GND": [(j, "A1")],
        "D+": [(j, "A6")],
        "D-": [(j, "A7")],
        "CC1": [(j, "A5")],
        "CC2": [(j, "B5")],
    }
    return BlockExpansion(bid, "usbc_sink_5v", comps, conns, ports)


def _ldo_3v3(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("U", SYM["ams1117"], "AMS1117-3.3", FP["sot223"], bid,
              Datasheet="https://www.advanced-monolithic.com/pdf/ds1117.pdf", fields=part_fields("C6186", "AMS1117-3.3")),
        _comp("C", SYM["c"], "10uF", FP["c0603"], bid, fields=capacitor_part_fields("10uF")),
        _comp("C", SYM["c"], "10uF", FP["c0603"], bid, fields=capacitor_part_fields("10uF")),
    ]
    u, cin, cout = 0, 1, 2
    conns = [
        PinConn(u, "1", ("power", "GND")),  # GND
        PinConn(u, "2", ("power", "+3V3")),  # VOUT (tab is also pin 2)
        PinConn(u, "3", ("net", "vin")),  # VIN
        PinConn(cin, "1", ("net", "vin")),
        PinConn(cin, "2", ("power", "GND")),
        PinConn(cout, "1", ("power", "+3V3")),
        PinConn(cout, "2", ("power", "GND")),
    ]
    ports = {
        "VIN": [(u, "3")],
        "VOUT": [(u, "2")],
        "GND": [(u, "1")],
    }
    return BlockExpansion(bid, "ldo_3v3", comps, conns, ports)


# GPIO pins of the ESP32-S3-WROOM-1 broken out as ports (pin number -> name).
ESP32_GPIO: list[tuple[str, str]] = [
    ("4", "IO4"), ("5", "IO5"), ("6", "IO6"), ("7", "IO7"), ("8", "IO15"),
    ("9", "IO16"), ("10", "IO17"), ("11", "IO18"), ("12", "IO8"), ("15", "IO3"),
    ("16", "IO46"), ("17", "IO9"), ("18", "IO10"), ("19", "IO11"), ("20", "IO12"),
    ("21", "IO13"), ("22", "IO14"), ("23", "IO21"), ("24", "IO47"), ("25", "IO48"),
    ("26", "IO45"), ("27", "IO0"),
    # The ordered part is ESP32-S3-WROOM-1-N8R8. Espressif datasheet v1.8
    # section 3.2 note b says IO35/IO36/IO37 connect to the octal PSRAM on
    # R8/R16V modules and are not available for other uses.
    ("31", "IO38"), ("32", "IO39"), ("33", "IO40"), ("34", "IO41"), ("35", "IO42"),
    ("36", "RXD0"), ("37", "TXD0"), ("38", "IO2"), ("39", "IO1"),
]


def _esp32s3_wroom1(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("U", SYM["esp32"], "ESP32-S3-WROOM-1", FP["esp32"], bid, placement="center",
              Datasheet="https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf", fields=part_fields("C2913201", "ESP32-S3-WROOM-1-N8R8")),
        _comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")),
        _comp("C", SYM["c"], "10uF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("10uF")),
        _comp("R", SYM["r"], "10k", FP["r0603"], bid, placement="near_module", fields=resistor_part_fields("10k")),
        _comp("C", SYM["c"], "1uF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("1uF")),
    ]
    mod, c1, c2, ren, cen = 0, 1, 2, 3, 4
    conns: list[PinConn] = [
        PinConn(mod, "1", ("power", "GND")),
        PinConn(mod, "40", ("power", "GND")),
        PinConn(mod, "41", ("power", "GND")),
        PinConn(mod, "2", ("power", "+3V3")),
        PinConn(mod, "3", ("net", "en")),
        PinConn(c1, "1", ("power", "+3V3")),
        PinConn(c1, "2", ("power", "GND")),
        PinConn(c2, "1", ("power", "+3V3")),
        PinConn(c2, "2", ("power", "GND")),
        PinConn(ren, "1", ("net", "en")),
        PinConn(ren, "2", ("power", "+3V3")),
        PinConn(cen, "1", ("net", "en")),
        PinConn(cen, "2", ("power", "GND")),
        PinConn(mod, "13", ("port", "USB_D-")),
        PinConn(mod, "14", ("port", "USB_D+")),
    ]
    ports: dict[str, list[tuple[int, str]]] = {
        "3V3": [(mod, "2")],
        "GND": [(mod, "1")],
        "EN": [(mod, "3")],
        "USB_D+": [(mod, "14")],
        "USB_D-": [(mod, "13")],
    }
    for pin, name in ESP32_GPIO:
        # GPIO pins are exposed as ports but left otherwise unconnected; the
        # spec's connections (usually to header_gpio blocks) wire them up.
        ports.setdefault(name, []).append((mod, pin))
    return BlockExpansion(bid, "esp32s3_wroom1", comps, conns, ports)


def _header_gpio(bid: str, params: dict[str, Any]) -> BlockExpansion:
    pins = params.get("pins")
    if pins is None:
        count = int(params.get("count", 6))
        names = [f"P{i + 1}" for i in range(count)]
    elif isinstance(pins, list) and pins and all(isinstance(p, str) for p in pins):
        names = list(pins)
    elif isinstance(pins, int):
        names = [f"P{i + 1}" for i in range(pins)]
    else:
        names = ["P1", "P2", "P3", "P4", "P5", "P6"]
    n = len(names)
    if n < 2 or n > 40:
        raise ValueError(f"header_gpio {bid}: pin count {n} out of supported range 2..40")
    comps = [
        _comp(
            "J",
            conn_lib_id(n),
            f"Conn_01x{n:02d}",
            conn_fp(n),
            bid,
            placement="edge_right",
            # Through-hole headers are normally hand-soldered on a JLC SMT order.
            # The LCSC assignment stays visible as sourcing evidence, while
            # params.assemble=true opts into fab assembly explicitly.
            dnp=not bool(params.get("assemble", False)),
            fields=part_fields(*HEADER_PARTS.get(n, ("", ""))),
        ),
    ]
    conns: list[PinConn] = []
    ports: dict[str, list[tuple[int, str]]] = {}
    for i, name in enumerate(names):
        pin = str(i + 1)
        upper = name.upper().lstrip("+")
        if upper in ("GND",):
            conns.append(PinConn(0, pin, ("power", "GND")))
        elif upper in ("3V3", "3.3V"):
            conns.append(PinConn(0, pin, ("power", "+3V3")))
        elif upper in ("5V", "VBUS"):
            conns.append(PinConn(0, pin, ("power", "+5V")))
        else:
            conns.append(PinConn(0, pin, ("port", name)))
            ports[name] = [(0, pin)]
        ports[f"pin{pin}"] = [(0, pin)]
    return BlockExpansion(bid, "header_gpio", comps, conns, ports)


def _led_indicator(bid: str, params: dict[str, Any]) -> BlockExpansion:
    color = str(params.get("color", "red"))
    r_ohms = str(params.get("r_ohms", "330"))
    led_lcsc, led_mpn = LED_PARTS.get(color.lower(), ("", ""))
    comps = [
        _comp("R", SYM["r"], r_ohms, FP["r0603"], bid, fields=resistor_part_fields(r_ohms)),
        _comp("D", SYM["led"], f"LED_{color}", FP["led0603"], bid, fields=part_fields(led_lcsc, led_mpn)),
    ]
    r, d = 0, 1
    conns = [
        PinConn(r, "1", ("port", "a")),
        PinConn(r, "2", ("net", "led_a")),
        PinConn(d, "2", ("net", "led_a")),  # Device:LED pin 2 = anode
        PinConn(d, "1", ("port", "k")),  # pin 1 = cathode
    ]
    ports = {"a": [(r, "1")], "k": [(d, "1")]}
    return BlockExpansion(bid, "led_indicator", comps, conns, ports)


def _button(bid: str, params: dict[str, Any]) -> BlockExpansion:
    function = str(params.get("function", "user"))
    comps = [
        _comp(
            "SW",
            SYM["sw"],
            "SW_Push",
            FP["sw"],
            bid,
            placement="edge_bottom",
            FUNCTION=function,
            fields=part_fields("C99271", "KMR231GLFS"),
        ),
    ]
    conns = [
        PinConn(0, "1", ("port", "p1")),
        PinConn(0, "2", ("port", "p2")),
    ]
    ports = {"p1": [(0, "1")], "p2": [(0, "2")]}
    return BlockExpansion(bid, "button", comps, conns, ports)


def _i2c_pullups(bid: str, params: dict[str, Any]) -> BlockExpansion:
    r = str(params.get("r_ohms", "4.7k"))
    comps = [
        _comp("R", SYM["r"], r, FP["r0603"], bid, fields=resistor_part_fields(r)),
        _comp("R", SYM["r"], r, FP["r0603"], bid, fields=resistor_part_fields(r)),
    ]
    conns = [
        PinConn(0, "1", ("port", "sda")),
        PinConn(0, "2", ("power", "+3V3")),
        PinConn(1, "1", ("port", "scl")),
        PinConn(1, "2", ("power", "+3V3")),
    ]
    ports = {"sda": [(0, "1")], "scl": [(1, "1")]}
    return BlockExpansion(bid, "i2c_pullups", comps, conns, ports)


def _swd_uart_header(bid: str, params: dict[str, Any]) -> BlockExpansion:
    names = params.get("pins") or ["3V3", "GND", "TXD", "RXD", "EN", "IO0"]
    params = dict(params)
    params["pins"] = names
    exp = _header_gpio(bid, params)
    exp.block_type = "swd_uart_header"
    for comp in exp.components:
        comp.placement = "edge_bottom"
    return exp


def _mounting_holes(bid: str, params: dict[str, Any]) -> BlockExpansion:
    count = int(params.get("count", 4))
    diameter = float(params.get("diameter_mm", 3.2))
    if abs(diameter - 3.2) > 1e-9:
        raise ValueError(f"mounting_holes {bid}: only the tested 3.2 mm M3 footprint is supported, got {diameter:g} mm")
    if count < 1 or count > 12:
        raise ValueError(f"mounting_holes {bid}: count {count} out of range 1..12")
    comps = [
        _comp("H", SYM["mh"], "MountingHole", FP["mh"], bid, placement="corner")
        for _ in range(count)
    ]
    return BlockExpansion(bid, "mounting_holes", comps, [], {})


GENERATORS = {
    "usbc_sink_5v": _usbc_sink_5v,
    "ldo_3v3": _ldo_3v3,
    "esp32s3_wroom1": _esp32s3_wroom1,
    "header_gpio": _header_gpio,
    "led_indicator": _led_indicator,
    "button": _button,
    "i2c_pullups": _i2c_pullups,
    "swd_uart_header": _swd_uart_header,
    "mounting_holes": _mounting_holes,
}


def expand_block(block_type: str, bid: str, params: dict[str, Any]) -> BlockExpansion:
    gen = GENERATORS.get(block_type)
    if gen is None:
        raise ValueError(f"unknown block type {block_type!r}")
    return gen(bid, params)


def block_ports(block_type: str, params: dict[str, Any]) -> set[str]:
    """Port names a block type exposes (used for spec validation)."""
    try:
        return set(expand_block(block_type, "x", params).ports.keys())
    except Exception:
        return set()
