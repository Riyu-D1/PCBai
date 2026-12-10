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
from pathlib import Path
from typing import Any, Literal, cast

import yaml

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
    "rp2040": "pcbai:RP2040",
    "stm32g0": "pcbai:STM32G070CBTx",
    "flash": "pcbai:W25Q32JVSS",
    "crystal": "pcbai:Crystal_GND24",
    "rs485": "pcbai:THVD1451D",
    "can": "pcbai:SN65HVD230",
    "opamp": "pcbai:Dual_OpAmp_8",
    "tps5430": "pcbai:TPS5430DDA",
    "drv8871": "pcbai:DRV8871DDA",
    "tp4056": "pcbai:TP4056-42-ESOP8",
    "dw01": "pcbai:DW01A",
    "dual_nmos": "pcbai:Dual_NMOS_6",
    "relay": "pcbai:G5V-1",
    "nmos": "pcbai:Q_NMOS_GSD",
    "schottky": "pcbai:D_Schottky",
    "tvs": "pcbai:D_TVS",
    "inductor": "pcbai:L",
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
    "qfn56": "QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm",
    "lqfp48": "LQFP-48_7x7mm_P0.5mm",
    "soic8": "SOIC-8_3.9x4.9mm_P1.27mm",
    "soic8_208": "SOIC-8_5.3x5.3mm_P1.27mm",
    "esop8": "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm_ThermalVias",
    "powerpad8": "TI_SO-PowerPAD-8_ThermalVias",
    "htsop8": "Texas_HTSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.4x3.1mm_ThermalVias",
    "sot23": "SOT-23",
    "relay": "Relay_SPDT_Omron_G5V-1",
    "crystal3225": "Crystal_SMD_3225-4Pin_3.2x2.5mm",
    "qwiic": "JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
    "sma": "D_SMA",
    "smb": "D_SMB",
    "power_inductor": "L_Sunlord_SWPA6045S",
}

# Default orderable parts selected from the public Bouni/JLCPCB current-parts
# snapshot downloaded on 2026-12-09. They are defaults, not hardware validation.
RESISTOR_PARTS = {
    "330": ("C23138", "0603WAF3300T5E"),
    "1k": ("C21190", "0603WAF1001T5E"),
    "4.7k": ("C23162", "0603WAF4701T5E"),
    "5.1k": ("C23186", "0603WAF5101T5E"),
    "10k": ("C25804", "0603WAF1002T5E"),
    "120": ("C22787", "0603WAF1200T5E"),
    "510": ("C23193", "0603WAF5100T5E"),
    "2k": ("C22975", "0603WAF2001T5E"),
    "13k": ("C22797", "0603WAF1302T5E"),
    "22k": ("C31850", "0603WAF2202T5E"),
    "100k": ("C25803", "0603WAF1003T5E"),
}
CAPACITOR_PARTS = {
    "100nF": ("C14663", "CC0603KRX7R9BB104"),
    "1uF": ("C15849", "CL10A105KB8NNNC"),
    "10uF": ("C19702", "CL10A106KP8NNNC"),
    "10nF": ("C57112", "0603B103K500NT"),
    "18pF": ("C1647", "CL10C180JB8NNNC"),
    "22pF": ("C1653", "CL10C220JB8NNNC"),
    "4.7uF": ("C19666", "CL10A475KO8NNNC"),
}
LED_PARTS = {
    "red": ("C2286", "KT-0603R"),
    "green": ("C2289", "KT-0603YG"),
}
HEADER_PARTS = {
    4: ("C124378", "B-2100S04P-A110"),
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


def _cap(value: str, bid: str, net_a: Endpoint, net_b: Endpoint, placement: str = "free") -> tuple[GenComponent, list[PinConn]]:
    comp = _comp("C", SYM["c"], value, FP["c0603"], bid, placement=placement, fields=capacitor_part_fields(value))
    return comp, [PinConn(0, "1", net_a), PinConn(0, "2", net_b)]


def _res(value: str, bid: str, net_a: Endpoint, net_b: Endpoint, placement: str = "free") -> tuple[GenComponent, list[PinConn]]:
    comp = _comp("R", SYM["r"], value, FP["r0603"], bid, placement=placement, fields=resistor_part_fields(value))
    return comp, [PinConn(0, "1", net_a), PinConn(0, "2", net_b)]


def _reindex(comps: list[GenComponent], conns: list[PinConn], ports: dict[str, list[tuple[int, str]]]) -> tuple[list[GenComponent], list[PinConn], dict[str, list[tuple[int, str]]]]:
    """Small helper kept explicit: generator-local component indexes are positional."""
    return comps, conns, ports


def _buck_3v3(bid: str, params: dict[str, Any]) -> BlockExpansion:
    """TPS5430 3.3V buck power stage.

    The feedback divider is 22k over 13k, giving about 3.29V from the 1.221V
    reference. This is a draft power supply, not a hardware-proven regulator.
    """
    comps = [
        _comp("U", SYM["tps5430"], "TPS5430DDAR", FP["powerpad8"], bid, placement="center",
              Datasheet="https://www.ti.com/lit/ds/symlink/tps5430.pdf", fields=part_fields("C9864", "TPS5430DDAR")),
        _comp("D", SYM["schottky"], "SS34", FP["sma"], bid, placement="near_module", fields=part_fields("C8678", "SS34")),
        _comp("L", SYM["inductor"], "10uH", FP["power_inductor"], bid, placement="near_module", fields=part_fields("C79272", "SWPA6045S100MT")),
    ]
    u, diode, ind = 0, 1, 2
    conns = [
        PinConn(u, "7", ("port", "VIN")),
        PinConn(u, "6", ("power", "GND")),
        PinConn(u, "9", ("power", "GND")),
        PinConn(u, "5", ("net", "en")),
        PinConn(u, "1", ("net", "boot")),
        PinConn(u, "8", ("net", "sw")),
        PinConn(u, "4", ("net", "fb")),
        PinConn(diode, "1", ("net", "sw")),
        PinConn(diode, "2", ("power", "GND")),
        PinConn(ind, "1", ("net", "sw")),
        PinConn(ind, "2", ("power", "+3V3")),
    ]
    ports: dict[str, list[tuple[int, str]]] = {"VIN": [(u, "7")], "VOUT": [(ind, "2")], "GND": [(u, "6")], "EN": [(u, "5")]}
    # Bootstrap, input/output capacitance, enable pull-up and feedback divider.
    for comp, endpoints in [
        (_comp("C", SYM["c"], "10nF", FP["c0603"], bid, fields=capacitor_part_fields("10nF")), [("1", ("net", "boot")), ("2", ("net", "sw"))]),
        (_comp("C", SYM["c"], "10uF", FP["c0603"], bid, fields=capacitor_part_fields("10uF")), [("1", ("port", "VIN")), ("2", ("power", "GND"))]),
        (_comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")), [("1", ("power", "+3V3")), ("2", ("power", "GND"))]),
        (_comp("C", SYM["c"], "22uF", FP["c0603"], bid, fields=part_fields("C59461", "CL10A226MQ8NRNC")), [("1", ("power", "+3V3")), ("2", ("power", "GND"))]),
        (_comp("R", SYM["r"], "100k", FP["r0603"], bid, fields=resistor_part_fields("100k")), [("1", ("net", "en")), ("2", ("port", "VIN"))]),
        (_comp("R", SYM["r"], "22k", FP["r0603"], bid, fields=resistor_part_fields("22k")), [("1", ("power", "+3V3")), ("2", ("net", "fb"))]),
        (_comp("R", SYM["r"], "13k", FP["r0603"], bid, fields=resistor_part_fields("13k")), [("1", ("net", "fb")), ("2", ("power", "GND"))]),
    ]:
        idx = len(comps)
        comps.append(comp)
        for pin, endpoint in endpoints:
            conns.append(PinConn(idx, pin, cast(Endpoint, endpoint)))
    exp = BlockExpansion(bid, "buck_3v3", comps, conns, ports)
    exp.warnings.append("TPS5430 power stage is a draft: verify feedback, diode, inductor current rating, input capacitance, thermal vias, and layout before ordering")
    return exp


def _lipo_charger_protect(bid: str, params: dict[str, Any]) -> BlockExpansion:
    prog = str(params.get("prog_ohms", "2k"))
    comps = [
        _comp("U", SYM["tp4056"], "TP4056-42-ESOP8", FP["esop8"], bid, placement="center", fields=part_fields("C16581", "TP4056-42-ESOP8")),
        _comp("U", SYM["dw01"], "DW01A", FP["sot23_6"], bid, placement="near_module", fields=part_fields("C351410", "DW01A")),
        _comp("Q", SYM["dual_nmos"], "FS8205A", FP["sot23_6"], bid, placement="near_module", fields=part_fields("C908265", "FS8205A")),
        _comp("R", SYM["r"], prog, FP["r0603"], bid, fields=resistor_part_fields(prog)),
        _comp("R", SYM["r"], "1k", FP["r0603"], bid, fields=resistor_part_fields("1k")),
        _comp("C", SYM["c"], "10uF", FP["c0603"], bid, fields=capacitor_part_fields("10uF")),
        _comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")),
    ]
    tp, dw, fet, rprog, rcs, cin, cbat = range(7)
    conns = [
        PinConn(tp, "4", ("port", "VIN")),
        PinConn(tp, "8", ("port", "VIN")),
        PinConn(tp, "3", ("net", "charger_gnd")),
        PinConn(tp, "9", ("net", "charger_gnd")),
        PinConn(tp, "1", ("net", "charger_gnd")),
        PinConn(tp, "5", ("net", "bat_plus")),
        PinConn(tp, "2", ("net", "prog")),
        PinConn(tp, "6", ("port", "CHRG")),
        PinConn(tp, "7", ("port", "STDBY")),
        PinConn(rprog, "1", ("net", "prog")),
        PinConn(rprog, "2", ("net", "charger_gnd")),
        PinConn(cin, "1", ("port", "VIN")),
        PinConn(cin, "2", ("net", "charger_gnd")),
        PinConn(cbat, "1", ("net", "bat_plus")),
        PinConn(cbat, "2", ("net", "charger_gnd")),
        PinConn(dw, "5", ("net", "bat_plus")),
        PinConn(dw, "6", ("net", "charger_gnd")),
        PinConn(dw, "2", ("net", "cs")),
        PinConn(rcs, "1", ("net", "cs")),
        PinConn(rcs, "2", ("net", "pack_minus")),
        PinConn(dw, "1", ("net", "gate_discharge")),
        PinConn(dw, "3", ("net", "gate_charge")),
        # FS8205A back-to-back pair: sources tied, drains interrupt the negative leg.
        PinConn(fet, "1", ("net", "fet_sources")),
        PinConn(fet, "4", ("net", "fet_sources")),
        PinConn(fet, "2", ("net", "gate_discharge")),
        PinConn(fet, "5", ("net", "gate_charge")),
        PinConn(fet, "6", ("net", "charger_gnd")),
        PinConn(fet, "3", ("net", "pack_minus")),
    ]
    ports = {
        "VIN": [(tp, "4")],
        "CHG_GND": [(tp, "3")],
        "B+": [(tp, "5")],
        "B-": [(fet, "3")],
        "OUT+": [(tp, "5")],
        "OUT-": [(fet, "6")],
        "CHRG": [(tp, "6")],
        "STDBY": [(tp, "7")],
    }
    exp = BlockExpansion(bid, "lipo_charger_protect", comps, conns, ports)
    exp.warnings.append("Li-ion charger/protection draft: B- is the cell-side pack negative and OUT- is the protected system negative; verify cell chemistry, charge current, thermistor use, DW01A/FS8205A pinout, and protection wiring against the selected datasheets before use")
    return exp


RP2040_GPIO = [(str(pin), f"GPIO{gpio}") for pin, gpio in [
    (2,0),(3,1),(4,2),(5,3),(6,4),(7,5),(8,6),(9,7),(11,8),(12,9),(13,10),(14,11),(15,12),(16,13),(17,14),(18,15),
    (27,16),(28,17),(29,18),(30,19),(31,20),(32,21),(34,22),(35,23),(36,24),(37,25),(38,26),(39,27),(40,28),(41,29),
]]


def _rp2040_core(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("U", SYM["rp2040"], "RP2040", FP["qfn56"], bid, placement="center",
              Datasheet="https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf", fields=part_fields("C2040", "RP2040")),
        _comp("U", SYM["flash"], "W25Q32JVSSIQ", FP["soic8_208"], bid, placement="near_module", fields=part_fields("C82344", "W25Q32JVSSIQ")),
        _comp("Y", SYM["crystal"], "12MHz", FP["crystal3225"], bid, placement="near_module", fields=part_fields("C9002", "X322512MSB4SI")),
        _comp("R", SYM["r"], "10k", FP["r0603"], bid, fields=resistor_part_fields("10k")),
    ]
    mcu, flash, xtal, rrun = range(4)
    conns: list[PinConn] = [
        PinConn(xtal, "1", ("net", "xin")),
        PinConn(xtal, "3", ("net", "xout")),
        PinConn(xtal, "2", ("power", "GND")),
        PinConn(xtal, "4", ("power", "GND")),
        PinConn(mcu, "20", ("net", "xin")),
        PinConn(mcu, "21", ("net", "xout")),
        PinConn(mcu, "19", ("power", "GND")),
        PinConn(mcu, "57", ("power", "GND")),
        PinConn(mcu, "44", ("power", "+3V3")),
        PinConn(mcu, "45", ("net", "dvdd")),
        PinConn(mcu, "23", ("net", "dvdd")),
        PinConn(mcu, "50", ("net", "dvdd")),
        PinConn(mcu, "24", ("port", "SWCLK")),
        PinConn(mcu, "25", ("port", "SWDIO")),
        PinConn(mcu, "26", ("net", "run")),
        PinConn(mcu, "46", ("port", "USB_D-")),
        PinConn(mcu, "47", ("port", "USB_D+")),
        PinConn(mcu, "51", ("net", "qspi_sd3")),
        PinConn(mcu, "52", ("net", "qspi_clk")),
        PinConn(mcu, "53", ("net", "qspi_sd0")),
        PinConn(mcu, "54", ("net", "qspi_sd2")),
        PinConn(mcu, "55", ("net", "qspi_sd1")),
        PinConn(mcu, "56", ("net", "qspi_cs")),
        PinConn(flash, "1", ("net", "qspi_cs")),
        PinConn(flash, "2", ("net", "qspi_sd1")),
        PinConn(flash, "3", ("net", "qspi_sd2")),
        PinConn(flash, "4", ("power", "GND")),
        PinConn(flash, "5", ("net", "qspi_sd0")),
        PinConn(flash, "6", ("net", "qspi_clk")),
        PinConn(flash, "7", ("net", "qspi_sd3")),
        PinConn(flash, "8", ("power", "+3V3")),
        PinConn(rrun, "1", ("net", "run")),
        PinConn(rrun, "2", ("power", "+3V3")),
    ]
    for pin in ("1", "10", "22", "33", "42", "43", "48", "49"):
        conns.append(PinConn(mcu, pin, ("power", "+3V3")))
    # Crystal load capacitors and power decoupling.
    for value, a, b in [
        ("18pF", ("net", "xin"), ("power", "GND")),
        ("18pF", ("net", "xout"), ("power", "GND")),
        ("1uF", ("net", "dvdd"), ("power", "GND")),
        ("100nF", ("power", "+3V3"), ("power", "GND")),
        ("100nF", ("power", "+3V3"), ("power", "GND")),
        ("100nF", ("power", "+3V3"), ("power", "GND")),
        ("10uF", ("power", "+3V3"), ("power", "GND")),
    ]:
        idx = len(comps)
        comps.append(_comp("C", SYM["c"], value, FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields(value)))
        conns.extend([PinConn(idx, "1", cast(Endpoint, a)), PinConn(idx, "2", cast(Endpoint, b))])
    ports: dict[str, list[tuple[int, str]]] = {
        "3V3": [(mcu, "1")], "GND": [(mcu, "57")], "USB_D+": [(mcu, "47")], "USB_D-": [(mcu, "46")],
        "SWCLK": [(mcu, "24")], "SWDIO": [(mcu, "25")], "RESET": [(mcu, "26")],
    }
    for pin, name in RP2040_GPIO:
        ports.setdefault(name, []).append((mcu, pin))
    exp = BlockExpansion(bid, "rp2040_core", comps, conns, ports)
    exp.warnings.append("RP2040 core uses a minimal decoupling/reset implementation; verify against the Raspberry Pi hardware design guide before ordering")
    return exp


def _stm32g0_core(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("U", SYM["stm32g0"], "STM32G070CBT6", FP["lqfp48"], bid, placement="center",
              Datasheet="https://www.st.com/resource/en/datasheet/stm32g070cb.pdf", fields=part_fields("C529338", "STM32G070CBT6")),
        _comp("R", SYM["r"], "10k", FP["r0603"], bid, fields=resistor_part_fields("10k")),
    ]
    mcu, rst = 0, 1
    conns = [
        PinConn(mcu, "4", ("power", "+3V3")),
        PinConn(mcu, "5", ("power", "+3V3")),
        PinConn(mcu, "6", ("power", "+3V3")),
        PinConn(mcu, "7", ("power", "GND")),
        PinConn(mcu, "10", ("net", "nrst")),
        PinConn(rst, "1", ("net", "nrst")),
        PinConn(rst, "2", ("power", "+3V3")),
        PinConn(mcu, "35", ("port", "SWDIO")),
        PinConn(mcu, "36", ("port", "SWCLK")),
    ]
    for value in ("100nF", "100nF", "4.7uF", "100nF"):
        idx = len(comps)
        comps.append(_comp("C", SYM["c"], value, FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields(value)))
        conns.extend([PinConn(idx, "1", ("power", "+3V3")), PinConn(idx, "2", ("power", "GND"))])
    idx = len(comps)
    comps.append(_comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")))
    conns.extend([PinConn(idx, "1", ("net", "nrst")), PinConn(idx, "2", ("power", "GND"))])
    ports: dict[str, list[tuple[int, str]]] = {
        "3V3": [(mcu, "6")], "GND": [(mcu, "7")], "RESET": [(mcu, "10")], "SWDIO": [(mcu, "35")], "SWCLK": [(mcu, "36")],
    }
    gpio = [
        ("11","PA0"),("12","PA1"),("13","PA2"),("14","PA3"),("15","PA4"),("16","PA5"),("17","PA6"),("18","PA7"),
        ("19","PB0"),("20","PB1"),("21","PB2"),("28","PA8"),("33","PA9"),("34","PA10"),("35","PA13"),("36","PA14"),("37","PA15"),
        ("42","PB3"),("43","PB4"),("44","PB5"),("45","PB6"),("46","PB7"),("47","PB8"),("48","PB9"),
    ]
    for pin, name in gpio:
        ports.setdefault(name, []).append((mcu, pin))
    exp = BlockExpansion(bid, "stm32g0_core", comps, conns, ports)
    exp.warnings.append("STM32G0 core draft has no crystal or boot-mode jumper; verify boot configuration, reset, and decoupling before ordering")
    return exp


def _rs485_transceiver(bid: str, params: dict[str, Any]) -> BlockExpansion:
    termination = bool(params.get("termination", False))
    comps = [
        _comp("U", SYM["rs485"], "THVD1451DR", FP["soic8"], bid, placement="center",
              Datasheet="https://www.ti.com/lit/ds/symlink/thvd1451.pdf", fields=part_fields("C2671319", "THVD1451DR")),
        _comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")),
    ]
    u, cap = 0, 1
    conns = [
        PinConn(u, "1", ("power", "+3V3")), PinConn(u, "4", ("power", "GND")),
        PinConn(u, "2", ("port", "RX")), PinConn(u, "3", ("port", "TX")),
        PinConn(u, "5", ("port", "Y")), PinConn(u, "6", ("port", "Z")),
        PinConn(u, "7", ("port", "B")), PinConn(u, "8", ("port", "A")),
        PinConn(cap, "1", ("power", "+3V3")), PinConn(cap, "2", ("power", "GND")),
    ]
    ports = {"RX": [(u,"2")], "TX": [(u,"3")], "A": [(u,"8")], "B": [(u,"7")], "Y": [(u,"5")], "Z": [(u,"6")], "3V3": [(u,"1")], "GND": [(u,"4")]}
    if termination:
        for pins in (("A", "B"), ("Y", "Z")):
            idx = len(comps)
            comps.append(_comp("R", SYM["r"], "120", FP["r0603"], bid, fields=resistor_part_fields("120")))
            conns.extend([PinConn(idx, "1", ("port", pins[0])), PinConn(idx, "2", ("port", pins[1]))])
    exp = BlockExpansion(bid, "rs485_transceiver", comps, conns, ports)
    exp.warnings.append("RS-485 draft omits fail-safe biasing and connector-specific protection; termination is optional because only one bus end should terminate")
    return exp


def _can_transceiver(bid: str, params: dict[str, Any]) -> BlockExpansion:
    termination = bool(params.get("termination", False))
    comps = [
        _comp("U", SYM["can"], "SN65HVD230DR", FP["soic8"], bid, placement="center",
              Datasheet="https://www.ti.com/lit/ds/symlink/sn65hvd230.pdf", fields=part_fields("C12084", "SN65HVD230DR")),
        _comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")),
    ]
    u, cap = 0, 1
    conns = [
        PinConn(u, "3", ("power", "+3V3")), PinConn(u, "2", ("power", "GND")),
        PinConn(u, "1", ("port", "TXD")), PinConn(u, "4", ("port", "RXD")),
        PinConn(u, "6", ("port", "CANL")), PinConn(u, "7", ("port", "CANH")),
        PinConn(u, "8", ("power", "GND")),
        PinConn(cap, "1", ("power", "+3V3")), PinConn(cap, "2", ("power", "GND")),
    ]
    ports = {"TXD": [(u,"1")], "RXD": [(u,"4")], "CANH": [(u,"7")], "CANL": [(u,"6")], "3V3": [(u,"3")], "GND": [(u,"2")]}
    if termination:
        idx = len(comps)
        comps.append(_comp("R", SYM["r"], "120", FP["r0603"], bid, fields=resistor_part_fields("120")))
        conns.extend([PinConn(idx, "1", ("port", "CANH")), PinConn(idx, "2", ("port", "CANL"))])
    exp = BlockExpansion(bid, "can_transceiver", comps, conns, ports)
    exp.warnings.append("CAN draft ties Rs to ground for high-speed mode and omits split termination/common-mode filtering; verify bus topology before ordering")
    return exp


def _opamp_audio_stage(bid: str, params: dict[str, Any]) -> BlockExpansion:
    """Single-supply NE5532 non-inverting preamp plus output buffer."""
    comps = [
        _comp("U", SYM["opamp"], "NE5532DR", FP["soic8"], bid, placement="center", fields=part_fields("C7426", "NE5532DR")),
    ]
    u = 0
    conns = [
        PinConn(u, "8", ("power", "+5V")), PinConn(u, "4", ("power", "GND")),
        PinConn(u, "3", ("net", "in_a")), PinConn(u, "2", ("net", "fb_a")), PinConn(u, "1", ("net", "out_a")),
        PinConn(u, "5", ("net", "out_a")), PinConn(u, "6", ("net", "out_b")), PinConn(u, "7", ("net", "out_b")),
    ]
    for comp, endpoints in [
        (_comp("C", SYM["c"], "1uF", FP["c0603"], bid, fields=capacitor_part_fields("1uF")), [("1", ("port", "in")), ("2", ("net", "in_a"))]),
        (_comp("R", SYM["r"], "100k", FP["r0603"], bid, fields=resistor_part_fields("100k")), [("1", ("net", "in_a")), ("2", ("net", "vref"))]),
        (_comp("R", SYM["r"], "100k", FP["r0603"], bid, fields=resistor_part_fields("100k")), [("1", ("power", "+5V")), ("2", ("net", "vref"))]),
        (_comp("R", SYM["r"], "100k", FP["r0603"], bid, fields=resistor_part_fields("100k")), [("1", ("net", "vref")), ("2", ("power", "GND"))]),
        (_comp("C", SYM["c"], "10uF", FP["c0603"], bid, fields=capacitor_part_fields("10uF")), [("1", ("net", "vref")), ("2", ("power", "GND"))]),
        (_comp("R", SYM["r"], "22k", FP["r0603"], bid, fields=resistor_part_fields("22k")), [("1", ("net", "out_a")), ("2", ("net", "fb_a"))]),
        (_comp("R", SYM["r"], "10k", FP["r0603"], bid, fields=resistor_part_fields("10k")), [("1", ("net", "fb_a")), ("2", ("net", "vref"))]),
        (_comp("C", SYM["c"], "10uF", FP["c0603"], bid, fields=capacitor_part_fields("10uF")), [("1", ("net", "out_b")), ("2", ("port", "out"))]),
        (_comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")), [("1", ("power", "+5V")), ("2", ("power", "GND"))]),
        (_comp("C", SYM["c"], "10uF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("10uF")), [("1", ("power", "+5V")), ("2", ("power", "GND"))]),
    ]:
        idx = len(comps)
        comps.append(comp)
        for pin, endpoint in endpoints:
            conns.append(PinConn(idx, pin, cast(Endpoint, endpoint)))
    ports = {"in": [(1, "1")], "out": [(8, "2")], "VCC": [(u,"8")], "GND": [(u,"4")]}
    exp = BlockExpansion(bid, "opamp_audio_stage", comps, conns, ports)
    exp.warnings.append("Audio preamp is a draft single-supply circuit using a decoupled VREF feedback reference so idle output stays near mid-rail; verify signal levels, capacitor polarity/type, gain, noise, and input protection")
    return exp


def _hbridge_driver(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("U", SYM["drv8871"], "DRV8871DDAR", FP["htsop8"], bid, placement="center",
              Datasheet="https://www.ti.com/lit/ds/symlink/drv8871.pdf", fields=part_fields("C75864", "DRV8871DDAR")),
        _comp("R", SYM["r"], "10k", FP["r0603"], bid, fields=resistor_part_fields("10k")),
        _comp("C", SYM["c"], "100nF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("100nF")),
        _comp("C", SYM["c"], "10uF", FP["c0603"], bid, placement="near_module", fields=capacitor_part_fields("10uF")),
    ]
    u, rlim, c1, c2 = range(4)
    conns = [
        PinConn(u, "5", ("port", "VM")), PinConn(u, "1", ("power", "GND")), PinConn(u, "7", ("power", "GND")), PinConn(u, "9", ("power", "GND")),
        PinConn(u, "3", ("port", "IN1")), PinConn(u, "2", ("port", "IN2")),
        PinConn(u, "4", ("net", "ilim")), PinConn(rlim, "1", ("net", "ilim")), PinConn(rlim, "2", ("power", "GND")),
        PinConn(u, "6", ("port", "OUT1")), PinConn(u, "8", ("port", "OUT2")),
        PinConn(c1, "1", ("port", "VM")), PinConn(c1, "2", ("power", "GND")),
        PinConn(c2, "1", ("port", "VM")), PinConn(c2, "2", ("power", "GND")),
    ]
    ports = {"VM": [(u,"5")], "GND": [(u,"1")], "IN1": [(u,"3")], "IN2": [(u,"2")], "OUT1": [(u,"6")], "OUT2": [(u,"8")]}
    exp = BlockExpansion(bid, "hbridge_driver", comps, conns, ports)
    exp.warnings.append("DRV8871 draft uses 10k ILIM and minimal local capacitance; verify current limit, motor bulk capacitance, thermal copper, and flyback behavior")
    return exp


def _relay_channel(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("K", SYM["relay"], "G5V-1-DC5", FP["relay"], bid, placement="center", fields=part_fields("C28695", "G5V-1 DC5")),
        _comp("Q", SYM["nmos"], "2N7002", FP["sot23"], bid, placement="near_module", fields=part_fields("C8545", "2N7002")),
        _comp("D", SYM["schottky"], "SS14", FP["sma"], bid, placement="near_module", fields=part_fields("C2480", "SS14")),
        _comp("R", SYM["r"], "1k", FP["r0603"], bid, fields=resistor_part_fields("1k")),
        _comp("R", SYM["r"], "100k", FP["r0603"], bid, fields=resistor_part_fields("100k")),
    ]
    relay, q, diode, rg, rpd = range(5)
    conns = [
        # Omron bottom-view diagram: coil pins 2/9, common contacts 5/6, switched contacts 1/10.
        PinConn(relay, "2", ("power", "+5V")),
        PinConn(relay, "9", ("net", "coil_low")),
        PinConn(relay, "5", ("port", "COM")),
        PinConn(relay, "6", ("port", "COM")),
        PinConn(relay, "1", ("port", "NO")),
        PinConn(relay, "10", ("port", "NC")),
        PinConn(q, "3", ("net", "coil_low")),
        PinConn(q, "2", ("power", "GND")),
        PinConn(q, "1", ("net", "gate")),
        PinConn(rg, "1", ("port", "CTRL")),
        PinConn(rg, "2", ("net", "gate")),
        PinConn(rpd, "1", ("net", "gate")),
        PinConn(rpd, "2", ("power", "GND")),
        PinConn(diode, "1", ("power", "+5V")),
        PinConn(diode, "2", ("net", "coil_low")),
    ]
    ports = {"CTRL": [(rg,"1")], "COM": [(relay,"5")], "NO": [(relay,"1")], "NC": [(relay,"10")], "5V": [(relay,"2")], "GND": [(q,"2")]}
    exp = BlockExpansion(bid, "relay_channel", comps, conns, ports)
    exp.warnings.append("Relay draft assumes G5V-1 5V coil and the datasheet bottom-view pinout; verify NO/NC orientation, contact rating, isolation/creepage, and coil supply before use")
    return exp


def _i2c_sensor_header(bid: str, params: dict[str, Any]) -> BlockExpansion:
    params = dict(params)
    params["pins"] = params.get("pins") or ["3V3", "GND", "SDA", "SCL"]
    exp = _header_gpio(bid, params)
    exp.block_type = "i2c_sensor_header"
    return exp


def _qwiic_connector(bid: str, params: dict[str, Any]) -> BlockExpansion:
    comps = [
        _comp("J", conn_lib_id(4), "Qwiic_SH_1x04", FP["qwiic"], bid, placement="edge_right", fields=part_fields("C160404", "SM04B-SRSS-TB(LF)(SN)")),
    ]
    # Qwiic/JST SH pin order: 1 GND, 2 3V3, 3 SDA, 4 SCL.
    conns = [
        PinConn(0, "1", ("power", "GND")),
        PinConn(0, "2", ("power", "+3V3")),
        PinConn(0, "3", ("port", "SDA")),
        PinConn(0, "4", ("port", "SCL")),
    ]
    ports = {"GND": [(0,"1")], "3V3": [(0,"2")], "SDA": [(0,"3")], "SCL": [(0,"4")]}
    return BlockExpansion(bid, "qwiic_connector", comps, conns, ports)


def _tvs_input_protection(bid: str, params: dict[str, Any]) -> BlockExpansion:
    value = str(params.get("value", "SMBJ5.0CA"))
    comps = [
        _comp("D", SYM["tvs"], value, FP["smb"], bid, placement="edge_bottom", fields=part_fields("C78424", "SMBJ5.0CA/TR13")),
    ]
    conns = [PinConn(0, "1", ("port", "in")), PinConn(0, "2", ("power", "GND"))]
    ports = {"in": [(0,"1")], "GND": [(0,"2")]}
    exp = BlockExpansion(bid, "tvs_input_protection", comps, conns, ports)
    exp.warnings.append("TVS input protection is a single bidirectional SMB part; verify standoff voltage, surge path, connector pinout, and whether series impedance is required")
    return exp


def terminal_fp(n_pins: int) -> str:
    return f"TerminalBlock_Phoenix_MKDS-1,5-{n_pins}-5.08_1x{n_pins:02d}_P5.08mm_Horizontal"


def _screw_terminal(bid: str, params: dict[str, Any]) -> BlockExpansion:
    pins = params.get("pins")
    if isinstance(pins, list) and pins and all(isinstance(p, str) for p in pins):
        names = list(pins)
    else:
        names = [f"P{i + 1}" for i in range(int(params.get("count", 2)))]
    n = len(names)
    if n not in (2, 3, 4):
        raise ValueError(f"screw_terminal {bid}: supported pin counts are 2, 3, and 4; got {n}")
    comps = [
        _comp("J", conn_lib_id(n), f"Terminal_01x{n:02d}", terminal_fp(n), bid, placement="edge_right",
              dnp=not bool(params.get("assemble", False)), fields=part_fields({2: "C5183929", 3: "C91154", 4: "C90087"}.get(n, ""), {2: "MKDS 1,5/ 2-5,08", 3: "1729131", 4: "1712805"}.get(n, ""))),
    ]
    conns: list[PinConn] = []
    ports: dict[str, list[tuple[int, str]]] = {}
    for i, name in enumerate(names):
        pin = str(i + 1)
        if name.upper() == "GND":
            conns.append(PinConn(0, pin, ("power", "GND")))
        elif name.upper() in ("5V", "VBUS"):
            conns.append(PinConn(0, pin, ("power", "+5V")))
        elif name.upper() in ("3V3", "3.3V"):
            conns.append(PinConn(0, pin, ("power", "+3V3")))
        else:
            conns.append(PinConn(0, pin, ("port", name)))
            ports[name] = [(0, pin)]
        ports[f"pin{pin}"] = [(0, pin)]
    return BlockExpansion(bid, "screw_terminal", comps, conns, ports)


def custom_block_definitions(search_paths: list[str | Path] | None = None) -> dict[str, dict[str, Any]]:
    """Load project-local declarative block definitions.

    Each ``<search path>/<block-type>/block.yaml`` may define fixed components and
    connections. Built-in blocks always win over a project-local definition with
    the same name so local experiments cannot silently change core behavior.
    """
    definitions: dict[str, dict[str, Any]] = {}
    for root_raw in search_paths or []:
        root = Path(root_raw)
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            path = child / "block.yaml"
            if not child.is_dir() or not path.exists():
                continue
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError) as exc:
                raise ValueError(f"custom block {path}: invalid YAML: {exc}") from exc
            if not isinstance(data, dict):
                raise ValueError(f"custom block {path}: expected a mapping")
            name = str(data.get("block") or child.name)
            if name in GENERATORS:
                continue
            if name in definitions:
                raise ValueError(f"custom block type {name!r} is defined more than once in {root}")
            definitions[name] = data
    return definitions


def _endpoint_from_text(text: str) -> Endpoint:
    kind, sep, name = text.partition(":")
    if not sep or kind not in {"power", "port", "net"} or not name:
        raise ValueError(f"custom endpoint {text!r}; expected power:NAME, port:NAME, or net:NAME")
    return (kind, name)  # type: ignore[return-value]


def expand_custom_block(data: dict[str, Any], bid: str, params: dict[str, Any], source: str = "project-local") -> BlockExpansion:
    """Expand the fixed declarative custom-block schema documented in docs/blocks/authoring.md."""
    block_type = str(data.get("block") or "custom")
    raw_components = data.get("components")
    raw_connections = data.get("connections")
    if not isinstance(raw_components, list) or not raw_components:
        raise ValueError(f"custom block {block_type}: components must be a non-empty list")
    if not isinstance(raw_connections, list):
        raise ValueError(f"custom block {block_type}: connections must be a list")

    key_to_index: dict[str, int] = {}
    comps: list[GenComponent] = []
    for i, item in enumerate(raw_components):
        if not isinstance(item, dict):
            raise ValueError(f"custom block {block_type}: components[{i}] must be a mapping")
        key = str(item.get("key") or f"c{i + 1}")
        if key in key_to_index:
            raise ValueError(f"custom block {block_type}: duplicate component key {key!r}")
        try:
            comp = _comp(
                str(item["prefix"]),
                str(item["lib_id"]),
                str(item["value"]),
                str(item["footprint"]),
                bid,
                placement=str(item.get("placement", "free")),
                dnp=bool(item.get("dnp", False)),
                fields={str(k): str(v) for k, v in (item.get("fields") or {}).items()},
            )
        except KeyError as exc:
            raise ValueError(f"custom block {block_type}: components[{i}] missing required key {exc}") from exc
        key_to_index[key] = len(comps)
        comps.append(comp)

    conns: list[PinConn] = []
    ports: dict[str, list[tuple[int, str]]] = {}
    for i, item in enumerate(raw_connections):
        if not isinstance(item, dict):
            raise ValueError(f"custom block {block_type}: connections[{i}] must be a mapping")
        key = str(item.get("component") or "")
        if key not in key_to_index:
            raise ValueError(f"custom block {block_type}: connections[{i}] references unknown component {key!r}")
        pin = str(item.get("pin") or "")
        if not pin:
            raise ValueError(f"custom block {block_type}: connections[{i}] missing pin")
        endpoint = _endpoint_from_text(str(item.get("endpoint") or ""))
        ci = key_to_index[key]
        conns.append(PinConn(ci, pin, endpoint))
        if endpoint[0] == "port":
            ports.setdefault(endpoint[1], []).append((ci, pin))
    if not ports:
        raise ValueError(f"custom block {block_type}: expose at least one port:NAME endpoint")
    exp = BlockExpansion(bid, block_type, comps, conns, ports)
    exp.warnings.append(f"custom {source} block {block_type}: user-authored circuit; verify pinout, parts, and layout before ordering")
    return exp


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
    "buck_3v3": _buck_3v3,
    "lipo_charger_protect": _lipo_charger_protect,
    "rp2040_core": _rp2040_core,
    "stm32g0_core": _stm32g0_core,
    "rs485_transceiver": _rs485_transceiver,
    "can_transceiver": _can_transceiver,
    "opamp_audio_stage": _opamp_audio_stage,
    "hbridge_driver": _hbridge_driver,
    "relay_channel": _relay_channel,
    "i2c_sensor_header": _i2c_sensor_header,
    "qwiic_connector": _qwiic_connector,
    "tvs_input_protection": _tvs_input_protection,
    "screw_terminal": _screw_terminal,
}


def expand_block(block_type: str, bid: str, params: dict[str, Any], search_paths: list[str | Path] | None = None) -> BlockExpansion:
    gen = GENERATORS.get(block_type)
    if gen is not None:
        return gen(bid, params)
    custom = custom_block_definitions(search_paths).get(block_type)
    if custom is None:
        raise ValueError(f"unknown block type {block_type!r}")
    return expand_custom_block(custom, bid, params)


def known_block_types(search_paths: list[str | Path] | None = None) -> list[str]:
    return sorted(set(GENERATORS) | set(custom_block_definitions(search_paths)))


def block_ports(block_type: str, params: dict[str, Any], search_paths: list[str | Path] | None = None) -> set[str]:
    """Port names a block type exposes (used for spec validation)."""
    return set(expand_block(block_type, "x", params, search_paths=search_paths).ports.keys())
