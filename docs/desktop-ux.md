# PCBai desktop UX specification

Status: layout specification for run 3, written 2026-12-11 after `docs/ux-research.md`. This defines structure and workflows, not proprietary visual styling. Implementation should keep PCBai's existing restrained technical identity and icons.

## Product principle

PCBai desktop is a local CAD workspace for any KiCad project. The application shell owns projects and evidence; schematic, PCB, 3D, parts, checks, journal, and agents are synchronized views of the same project. Nothing in the layout is specific to the eight gallery boards.

## Desktop shell

### Home screen

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ PCBai                              Search projects/commands       Settings   │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  Start                                  Environment                          │
│  ┌───────────────────────────────┐      ┌─────────────────────────────────┐  │
│  │ New board                     │      │ KiCad 10.0.8 detected           │  │
│  │ Open KiCad project…           │      │ Parts snapshot 2026-12-10       │  │
│  │ Open example                  │      │ MCP server ready                │  │
│  └───────────────────────────────┘      │ JLC live API not configured     │  │
│                                         └─────────────────────────────────┘  │
│  Recent projects                                                             │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │ sensor-node        modified 10 min ago       gate blocked              │  │
│  │ motor-carrier      modified yesterday        ready for signoff         │  │
│  └────────────────────────────────────────────────────────────────────────┘  │
│                                                                              │
│  Examples and gallery                                                        │
│  [ESP32-S3 breakout] [RP2040 breakout] [Power supply] [Motor driver] …       │
└──────────────────────────────────────────────────────────────────────────────┘
```

Requirements:

- Recent projects are real local projects with modified time and gate/check status.
- The environment card is honest: green only when the exact capability works.
- Missing KiCad does not block opening/viewing files, but ERC/DRC/export actions explain what is unavailable.
- No fake templates beyond examples that exist in the repo or user-chosen local specs.

### Workspace frame

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ ☰ Home  Untitled*   [Schematic] [PCB] [3D] [Parts] [Manufacture]   ⌘K  🌓  ↶↷ │
├───────────────┬──────────────────────────────────────────────────┬───────────┤
│ Browser       │ Workspace canvas/document area                   │ Inspector │
│               │                                                  │           │
│ Files         │ ┌──────────────────────────────────────────────┐ │ Selection │
│ Design        │ │                                              │ │ Ref C4    │
│ Nets          │ │          schematic / PCB / 3D canvas         │ │ Value …   │
│ Layers        │ │                                              │ │ Footprint │
│ Parts         │ └──────────────────────────────────────────────┘ │ Placement │
│ Findings      │                                                  │ Actions   │
│               │ Context toolbar floats above canvas            │           │
├───────────────┴──────────────────────────────────────────────────┴───────────┤
│ Messages | Checks | Journal | Agents | Console                              ▴│
└──────────────────────────────────────────────────────────────────────────────┘
```

Desktop minimum useful width: 1100 px. Below that, Browser and Inspector become overlay drawers rather than disappearing.

### Panel defaults

| Panel | Default | Width/height | Collapse |
|---|---|---:|---|
| Left browser | visible | 260 px, resizable 200–420 px | `Ctrl/Cmd+B` |
| Right inspector | visible when selection exists or canvas active | 300 px, resizable 240–480 px | `Ctrl/Cmd+J` |
| Bottom panel | collapsed to 34 px strip | expanded 180–360 px | `` Ctrl/Cmd+` `` |
| Context toolbar | visible | max one row | auto-hidden in presentation/fullscreen only |

## Workspace tabs

### Schematic

Center canvas uses KiCanvas. Context toolbar:

```text
Add component | Add wire | Label net | Power | ERC | Highlight net | Cross-probe
```

Left browser relevant sections:

- sheet hierarchy;
- symbols by reference;
- nets;
- design blocks;
- remote/imported libraries.

Right inspector:

- selected symbol reference/value/footprint/LCSC/DNP/datasheet;
- pin/net table;
- journal-backed edit actions;
- alternatives/swap only when a selection supports it.

Bottom Checks tab:

- ERC errors first, warnings second;
- clicking a finding selects/zooms the object;
- each row carries check source and timestamp.

### PCB

Context toolbar:

```text
Place sync | Route sync | DRC | Refill zones | Highlight net | Cross-probe | Measure
```

Left browser relevant sections:

- footprints;
- nets;
- copper/technical layers;
- placement groups/blocks;
- DRC findings.

Right inspector:

- X/Y/rotation/side numeric fields;
- nudge/rotate/flip;
- footprint/source/3D state;
- ratsnest/net information;
- journal-backed edits and undo affordance.

Bottom Checks tab:

- DRC/parity/unrouted/zone findings;
- source distinguishes KiCad DRC, PCBai quality checks, and gate findings.

### 3D

Context toolbar:

```text
Top | Bottom | Iso | Zoom fit | Model report | Cross-probe
```

Right inspector:

- selected footprint/reference/model status;
- missing model reason;
- camera preset state.

The 3D view is not a separate product mode; selection stays synchronized with schematic and PCB.

### Parts

Parts is a document tab rather than a detached dashboard page.

- Left: BOM groups, Basic/Preferred/Extended, missing/problem lines.
- Center: parts table with provider, date, stock, cost, fit reason.
- Right: selected line evidence, alternatives, rotation/package verification.
- Bottom: snapshot/provider messages.

Every number shows provider and fetch/snapshot date beside it or in an immediately visible evidence line.

### Manufacture

Manufacture combines the existing gate/fab/release flow into a CAD-like output workspace.

Sections:

1. Outputs: BOM, CPL, Gerber zip, GLB/render, gate report.
2. Checks: ERC/DRC/package/rotation/stock/layout metrics/release validation.
3. Human review: pin-1/polarity cards, sign-off, fab-review reply.
4. Release: output directory, zip validation, checklist.

The UI must never imply ordering or fab acceptance. Human sign-off and human-recorded events remain explicit.

## Shared selection and cross-probing

State model:

```ts
type Selection =
  | { kind: "component"; ref: string }
  | { kind: "pin"; ref: string; pin: string }
  | { kind: "net"; net: string }
  | { kind: "finding"; source: string; id: string }
```

Rules:

- Selection is global to the open project, not local to one tab.
- Switching Schematic ↔ PCB ↔ 3D preserves it.
- Cross-probe centers/zooms the counterpart when the user chooses Cross-probe or presses `Shift+X`.
- Passive selection sync does not steal camera position unless the target object is off-screen; active cross-probe may center it.
- Missing counterpart is an explicit inspector message, not silence.
- KiCanvas remains the render surface; DesignGraph is the authoritative mapping for refs/pins/nets.

## Context-sensitive behavior

| Context | Visible primary actions | Hidden unless relevant |
|---|---|---|
| No project | New/Open/Examples | DRC, release, parts update |
| Schematic | Add component, ERC, highlight, cross-probe | routing actions |
| PCB | placement/routing sync, DRC, refill, measure | schematic drawing actions |
| 3D | camera/model report | net editing |
| Parts | fit/refresh/swap evidence | canvas drawing |
| Manufacture | run gate, export, validate release | direct object placement |

## Keyboard/mouse/trackpad defaults

Text inputs always receive keys first. Canvas shortcuts apply only when focus is not in an editable field.

| Action | Default |
|---|---|
| Command palette | `Ctrl/Cmd+K` |
| Find in project | `Ctrl/Cmd+F` |
| Save/autosave flush | `Ctrl/Cmd+S` |
| Undo/redo | `Ctrl/Cmd+Z`, `Ctrl+Shift+Z`/`Ctrl+Y` |
| Schematic/PCB/3D | `1`, `2`, `3` |
| Parts/Manufacture | `4`, `5` |
| Cross-probe | `Shift+X` |
| Clear/cancel | `Esc` |
| Zoom fit | `0` |
| Pan | middle-drag, Space-drag, or two-finger trackpad drag |
| Zoom | wheel/pinch |
| Box select | left-drag on empty canvas |
| Orbit in 3D | left-drag or configured CAD preset |

Navigation presets are a later settings item. The first desktop version ships one documented default and does not pretend presets exist.

## Autosave, crash recovery, undo

- KiCad files remain source of truth.
- Edits through PCBai commands are journaled before being treated as successful.
- Autosave means flushing pending application state and command metadata; it must not silently overwrite externally modified KiCad files.
- The top bar shows `Saved`, `Saving…`, `External change`, or `Recovery available`.
- On startup after a crash, Home shows recovery only when a real journal/metadata state exists. The user chooses inspect/discard/restore; no automatic destructive restore.
- Undo/redo uses the command journal and is visible in the bottom Journal tab.

## Desktop-native behavior

- Native menu commands map to the same command registry as toolbar/palette actions.
- `.kicad_pro` file association opens the project workspace.
- Dragging a `.kicad_pro`, `.kicad_sch`, or `.kicad_pcb` onto Home opens/imports its project.
- Recent projects use OS-safe paths and disappear cleanly when files move.
- API keys for optional network/AI features live in the OS keychain. Files may store only key presence/metadata, never secrets.

## Accessibility and clarity

- All canvas-adjacent actions have keyboard-accessible equivalents in toolbar/palette.
- Left/right/bottom panels are reachable by keyboard shortcuts and screen-reader labels.
- Light/dark contrast is validated; canvas colors are not the only carrier for error state.
- No raw JSON in normal panels. Advanced raw details belong behind an explicit disclosure.
- Empty states say exactly what is missing and what action is available.

## Implementation slices

1. Desktop research/spec (this document).
2. React workspace shell: Home, document tabs, browser/inspector/bottom-panel layout, shared selection state.
3. Cross-probe selection wiring across KiCanvas, 3D, parts/findings.
4. Desktop wrapper/installer and native menu/file-open behavior.
5. Manufacturing/checks consolidation and performance validation.

Each slice must preserve existing web behavior where feasible; the desktop app is not a rewrite of the rendering or KiCad core.
