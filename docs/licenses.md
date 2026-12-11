# Licensing and third-party use

PCBai original code is MIT-licensed. This document records how external projects may be used. URLs and license-file observations were checked on 2026-12-09 unless a newer date is stated in a row. It is not legal advice.

## Copyleft boundary

KiCad and Freerouting are GPL-licensed external programs. They may be executed as separate processes, with inputs and outputs passed through files or process pipes. PCBai must not vendor, import, link, or derive code from them.

The same process-isolation pattern is acceptable for optional conversion tools even when their license is permissive: process boundaries make provenance, failure, and replacement easier to audit.

## Verified project/license table

| Project | Verified use in PCBai | License observed | Source |
|---|---|---|---|
| KiCad | External validation/export executable (`kicad-cli`) | GPL-3.0-or-later family; verify exact notices before redistribution | <https://www.kicad.org/> and <https://docs.kicad.org/10.0/en/cli/cli.html> |
| Bouni/kicad-jlcpcb-tools | Format/workflow reference; optional runtime parts snapshot, not vendored | MIT (`master/LICENSE`) | <https://github.com/Bouni/kicad-jlcpcb-tools> |
| bennymeg/Fabrication-Toolkit | Format/workflow reference; community rotation regex rows adapted from `plugins/transformations.csv` with `verified=no` provenance | Apache-2.0 (`master/LICENSE`) | <https://github.com/bennymeg/Fabrication-Toolkit> |
| matthewlai/JLCKicadTools | Rotation-table provenance reviewed; GPL CSV deliberately not copied into this MIT repository (ADR 0013) | GPL-3.0 (`master/LICENSE`) | <https://github.com/matthewlai/JLCKicadTools> |
| yaqwsx/jlcparts | Snapshot-schema inspiration | MIT (`master/LICENSE`) | <https://github.com/yaqwsx/jlcparts> |
| freerouting/freerouting | Optional external autorouter executable | GPL-3.0 (`master/LICENSE`) | <https://github.com/freerouting/freerouting> |
| tscircuit/tscircuit-autorouter | Optional autorouting implementation behind bridge | MIT (`main/LICENSE`) | <https://github.com/tscircuit/tscircuit-autorouter> |
| wokwi/easyeda2kicad | Optional external conversion executable | MIT (`master/LICENSE`) | <https://github.com/wokwi/easyeda2kicad> |
| yaqwsx/KiKit | Optional external panelization executable | MIT (PyPI classifier, checked 2026-12-09) | <https://github.com/yaqwsx/KiKit> |
| openscopeproject/InteractiveHtmlBom | Optional external interactive-BOM executable | MIT (`master/LICENSE` and PyPI metadata, checked 2026-12-09) | <https://github.com/openscopeproject/InteractiveHtmlBom> |
| mistune | Direct runtime dependency for Markdown-to-HTML gate report rendering | BSD-3-Clause (PyPI metadata, checked 2026-12-10) | <https://github.com/lepture/mistune> |
| Electron / electron-builder / electron-updater | Desktop shell and installer tooling; Electron runtime is shipped inside desktop installers | Electron MIT; electron-builder/updater MIT; bundled Chromium/Node notices ship in `LICENSES.chromium.html` inside Electron artifacts (checked 2026-12-11) | <https://github.com/electron/electron>, <https://github.com/electron-userland/electron-builder> |
| PyInstaller | Build-time packager for the localhost Python API sidecar; not imported by PCBai runtime code | GPL-2.0-or-later with special exception permitting distribution of frozen applications (PyPI metadata, checked 2026-12-11) | <https://pyinstaller.org/> |
| ESLint / @eslint/js / typescript-eslint / eslint-plugin-react-hooks | Development-only TypeScript/React lint tooling; not shipped in the app bundle | MIT (npm package metadata, checked 2026-12-10) | <https://github.com/eslint/eslint>, <https://github.com/typescript-eslint/typescript-eslint>, <https://github.com/facebook/react> |
| lucide-react | Browser UI icon components | ISC (npm metadata, checked 2026-12-10) | <https://github.com/lucide-icons/lucide> |
| theacodes/kicanvas | Bundled browser viewer build at upstream commit `b031159eb74aaa7eef2b026fd85d35bc05ff2095` plus PCBai patch `patches/0001-webgl-overlay-no-inversion.patch` | MIT (`LICENSE.md`) | <https://github.com/theacodes/kicanvas> |
| kicad/libraries/kicad-footprints | Vendored generator footprints; 41 files byte-identical at commit `eccfd9e53926f0d28096f0b80a9e49ecb21f19f5`, three Phoenix terminal footprints byte-identical to the installed KiCad 10.0.8 library, plus one ESP32 keepout layer-list adaptation (checked 2026-12-10) | CC-BY-SA 4.0 with KiCad library exception (`LICENSE.md`); license copy vendored in `packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md` | <https://gitlab.com/kicad/libraries/kicad-footprints> |
| kicad/libraries/kicad-symbols | Generator symbols copied/adapted into `pcbai.kicad_sym` from upstream `kicad-symbols` commit `63659d9742145fe38f5a04081971d3ca3944c313` and the installed KiCad 10.0.8 library, then combined into PCBai's compact generator library (checked 2026-12-10) | CC-BY-SA 4.0 with KiCad library exception (`LICENSE.md`); license copy vendored in `packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md` | <https://gitlab.com/kicad/libraries/kicad-symbols> |
| aklofas/kicad-happy | Agent-workflow/reference ideas only | MIT (`main/LICENSE`) | <https://github.com/aklofas/kicad-happy> |
| John-owo/pcb-agent-workflow | Workflow/reference ideas only | MIT (`main/LICENSE`) | <https://github.com/John-owo/pcb-agent-workflow> |

## EasyEDA package geometry endpoint

`pcbai parts verify-footprints` uses the unofficial keyless endpoint `https://easyeda.com/api/products/{lcsc}/components`, the same endpoint easyeda2kicad calls. The endpoint response observed on 2026-12-10 states that official-library CAD data belongs to JLCEDA/EasyEDA and requires prominent attribution to “JLCEDA/EasyEDA Official Library” with links to <https://lceda.cn/> and <https://easyeda.com>. PCBai does not vendor the responses in this repository; user-initiated responses are cached on the user's machine under `~/.cache/pcbai/easyeda/`. The endpoint is unofficial and may change without notice.

## Dependency policy

1. Record every direct runtime dependency in the relevant package manifest and in `THIRD_PARTY_NOTICES.md`.
2. Prefer permissively licensed dependencies for imported or linked code.
3. Do not commit supplier databases, large part snapshots, proprietary datasheets, credentials, or generated fabrication archives.
4. Do not copy nontrivial code from reference projects unless its license permits copying and the copied portion carries attribution. Prefer clean-room implementation for narrow CSV formats.
5. Keep license conclusions verifiable: cite the exact upstream license file path or page and the date checked.

## Distribution consequences

PCBai distributions may include instructions for installing KiCad or Freerouting but must not bundle those programs unless licensing obligations are deliberately handled. The CI container use of a KiCad image is testing infrastructure, not redistribution of a combined work.

