"""Shared fixtures: a small but realistic KiCad 10 project."""

import json
import shutil
from pathlib import Path

import pytest

TEMPLATE_DIR = Path(__file__).parents[2] / "packages" / "core" / "pcbai_core" / "kicad" / "templates"

DEVICE_SYMBOL_LIBRARY = """(kicad_symbol_lib
  (version 20251024)
  (generator "pcbai-test-fixture")
  (symbol "R"
    (pin_numbers
      (hide yes)
    )
    (pin_names
      (offset 0)
    )
    (exclude_from_sim no)
    (in_bom yes)
    (on_board yes)
    (in_pos_files yes)
    (duplicate_pin_numbers_are_jumpers no)
    (property "Reference" "R"
      (at 2.032 0 90)
      (show_name no)
      (do_not_autoplace no)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (property "Value" "R"
      (at 0 0 90)
      (show_name no)
      (do_not_autoplace no)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (property "Footprint" ""
      (at -1.778 0 90)
      (show_name no)
      (do_not_autoplace no)
      (hide yes)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (property "Datasheet" ""
      (at 0 0 0)
      (show_name no)
      (do_not_autoplace no)
      (hide yes)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (property "Description" "Resistor"
      (at 0 0 0)
      (show_name no)
      (do_not_autoplace no)
      (hide yes)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (property "ki_keywords" "R res resistor"
      (at 0 0 0)
      (show_name no)
      (do_not_autoplace no)
      (hide yes)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (property "ki_fp_filters" "R_*"
      (at 0 0 0)
      (show_name no)
      (do_not_autoplace no)
      (hide yes)
      (effects
        (font
          (size 1.27 1.27)
        )
      )
    )
    (symbol "R_0_1"
      (rectangle
        (start -1.016 -2.54)
        (end 1.016 2.54)
        (stroke
          (width 0.254)
          (type default)
        )
        (fill
          (type none)
        )
      )
    )
    (symbol "R_1_1"
      (pin passive line
        (at 0 3.81 270)
        (length 1.27)
        (name ""
          (effects
            (font
              (size 1.27 1.27)
            )
          )
        )
        (number "1"
          (effects
            (font
              (size 1.27 1.27)
            )
          )
        )
      )
      (pin passive line
        (at 0 -3.81 90)
        (length 1.27)
        (name ""
          (effects
            (font
              (size 1.27 1.27)
            )
          )
        )
        (number "2"
          (effects
            (font
              (size 1.27 1.27)
            )
          )
        )
      )
    )
    (embedded_fonts no)
  )
)
"""

SCH_WITH_PARTS = """(kicad_sch
  (version 20250114)
  (generator "eeschema")
  (uuid "00000000-0000-0000-0000-0000000000aa")
  (paper "A4")
  (lib_symbols)
  (symbol
    (lib_id "Device:R")
    (at 100 100 0)
    (unit 1)
    (exclude_from_sim no)
    (in_bom yes)
    (on_board yes)
    (dnp no)
    (uuid "11111111-1111-1111-1111-111111111111")
    (property "Reference" "R1" (at 100 98 0))
    (property "Value" "10k" (at 100 102 0))
    (property "Footprint" "Resistor_SMD:R_0603_1608Metric" (at 100 104 0))
    (property "LCSC" "C25804" (at 100 106 0))
  )
  (symbol
    (lib_id "Device:C")
    (at 120 100 0)
    (unit 1)
    (in_bom yes)
    (on_board yes)
    (uuid "22222222-2222-2222-2222-222222222222")
    (property "Reference" "C1" (at 120 98 0))
    (property "Value" "100nF" (at 120 102 0))
    (property "Footprint" "Capacitor_SMD:C_0603_1608Metric" (at 120 104 0))
  )
  (sheet_instances
    (path "/" (page "1"))
  )
)
"""

PCB_WITH_PARTS = """(kicad_pcb
  (version 20260206)
  (generator "pcbnew")
  (generator_version "10.0")
  (general (thickness 1.6))
  (paper "A4")
  (layers
    (0 "F.Cu" signal)
    (2 "B.Cu" signal)
    (25 "Edge.Cuts" user)
  )
  (setup)
  (net 0 "")
  (net 1 "GND")
  (net 2 "+3V3")
  (gr_rect (start 0 0) (end 50 50) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts"))
  (footprint "Resistor_SMD:R_0603_1608Metric"
    (layer "F.Cu")
    (uuid "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    (at 10 10 90)
    (property "Reference" "R1")
    (property "Value" "10k")
    (property "LCSC" "C25804")
    (pad "1" smd rect (at -0.8 0) (size 0.9 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (net 1 "GND"))
    (pad "2" smd rect (at 0.8 0) (size 0.9 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (net 2 "+3V3"))
  )
  (footprint "Capacitor_SMD:C_0603_1608Metric"
    (layer "B.Cu")
    (uuid "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
    (at 20 20 0)
    (property "Reference" "C1")
    (property "Value" "100nF")
    (pad "1" smd rect (at -0.8 0) (size 0.9 0.9) (layers "B.Cu" "B.Paste" "B.Mask") (net 1 "GND"))
    (pad "2" smd rect (at 0.8 0) (size 0.9 0.9) (layers "B.Cu" "B.Paste" "B.Mask") (net 2 "+3V3"))
  )
)
"""

PRO = {
    "meta": {"filename": "demo.kicad_pro", "version": 1},
    "sheets": [],
    "text_variables": {},
}


@pytest.fixture()
def project_dir(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    root.mkdir()
    (root / "demo.kicad_sch").write_text(SCH_WITH_PARTS, encoding="utf-8")
    (root / "demo.kicad_pcb").write_text(PCB_WITH_PARTS, encoding="utf-8")
    (root / "demo.kicad_pro").write_text(json.dumps(PRO), encoding="utf-8")
    (root / "Device.kicad_sym").write_text(DEVICE_SYMBOL_LIBRARY, encoding="utf-8")
    (root / ".pcbai").mkdir()
    return root


@pytest.fixture()
def blank_project_dir(tmp_path: Path) -> Path:
    root = tmp_path / "blank"
    root.mkdir()
    shutil.copyfile(TEMPLATE_DIR / "blank.kicad_sch", root / "blank.kicad_sch")
    shutil.copyfile(TEMPLATE_DIR / "blank.kicad_pcb", root / "blank.kicad_pcb")
    (root / "blank.kicad_pro").write_text(json.dumps(PRO), encoding="utf-8")
    (root / "Device.kicad_sym").write_text(DEVICE_SYMBOL_LIBRARY, encoding="utf-8")
    (root / ".pcbai").mkdir()
    return root
