# UX research: how real CAD/EDA apps are organised

Date studied: 2026-12-11. Scope: KiCad open-source code/docs first; Fusion 360 Electronics, Shapr3D, Altium Designer, and EasyEDA Pro as secondary product references. This is a structural workflow study only. PCBai must not copy proprietary artwork, icons, trade dress, or exact branding.

## Sources

Primary KiCad evidence:

- KiCad Project Manager manual: <https://docs.kicad.org/master/en/kicad/kicad.html>
- KiCad Schematic Editor manual: <https://docs.kicad.org/10.0/en/eeschema/eeschema.html>
- KiCad PCB Editor manual: <https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html>
- KiCad source at commit `d74cd5af30e7d28629e96d47a382f55060b3c248` (`eeschema/sch_edit_frame.cpp`, `pcbnew/pcb_edit_frame.cpp`, `kicad/` project-manager sources)

Secondary references:

- Fusion Electronics design document: <https://help.autodesk.com/view/fusion360/ENU/?guid=ECD-DESIGNS-DOCS-CPT>
- Fusion persistent panels: <https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-INFO-PANELS-CPT.htm>
- Fusion navigation bar: <https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-NAV-BAR-CPT.htm>
- Fusion cross-selection update: <https://www.autodesk.com/products/fusion-360/blog/march-2024-product-update-whats-new/>
- Shapr3D modeling space: <https://support.shapr3d.com/hc/en-us/articles/7873880676508-Shapr3D-modeling-space>
- Shapr3D shortcuts/gestures: <https://support.shapr3d.com/hc/en-us/articles/7873906073884-Keyboard-shortcuts-gestures-and-hotkeys>
- Shapr3D navigation presets: <https://support.shapr3d.com/hc/en-us/articles/7873881091356-Navigation-Presets>
- Altium environment/panels: <https://www.altium.com/documentation/altium-designer/design-environment-elements>
- Altium cross-probing: <https://www.altium.com/documentation/altium-designer/sch-pcb/cross-probing-selecting>
- Altium Navigator panel: <https://www.altium.com/documentation/altium-designer/sch-pcb/navigator-panel>
- EasyEDA Pro UI: <https://prodocs.easyeda.com/en/introduction/introduction-ui/>
- EasyEDA Pro cross probe: <https://prodocs.easyeda.com/en/schematic/design-cross-probe/> and <https://prodocs.easyeda.com/en/pcb/design-cross-probe/>
- EasyEDA window arrangement: <https://prodocs.easyeda.com/en/schematic/view-windows/>

## 1. Project/document model and app shell

### KiCad

The project manager is the application shell. It creates/opens projects, shows the project file tree on the left, and launches the Schematic Editor, PCB Editor, library editors, Gerber Viewer, calculator, drawing-sheet editor, and Plugin/Content Manager. KiCad 10/11 documentation also describes project backups/autosave, archives, jobsets, templates, and Git integration in the project manager.

Important shape: the project is the persistent object; editors are workspaces over files in that project. The shell does not pretend the schematic or PCB is the project.

Source confirmation in KiCad code: `kicad/` contains project-manager file-io/import/job-runner/dialog code, while editor frames live separately under `eeschema/` and `pcbnew/`.

### Fusion 360 Electronics

Fusion uses an umbrella **Electronics Design document**. It owns synchronisation between separate schematic, 2D PCB, and 3D PCB documents. Those documents normally open as tabs in one window and can be undocked side by side. New designs start with the umbrella design plus schematic; 2D/3D PCB documents are derived and synchronised.

Important shape: a top-level container plus document tabs. Consistency is a first-class product concept, not a hidden file-export step.

### Shapr3D

Shapr3D uses a Dashboard for recent projects and a focused modeling space for the open project. The top bar has Back to Dashboard, project name/sync, file menu, undo/redo, view/controls, and export. Most of the screen is the model canvas; chrome is sparse and consistent.

Important shape: home/recent-projects shell, then one distraction-free workspace. It proves professional does not have to mean crowded.

### Altium Designer

Altium is panel-centric. The Projects panel is pinned/docked on the left at startup; other panels are opened through a bottom-right Panels control and can dock, stack, float, or tab together. Documents open in a central design space with tabs and split-view support.

Important shape: highly configurable docked panels around a document workspace. Powerful but dense.

### EasyEDA Pro

EasyEDA Pro has a fixed Start-page tab, document tabs, project list/library access on the left, quick-start actions in the center, and recent designs/devices/packages/reuse blocks in the bottom panel. Schematic/PCB/library documents are tabs; tabs can split/tile.

Important shape: cloud/library-centric home plus tabbed engineering documents and fast access to reusable parts.

## 2. Toolbars, command palette, and context-sensitive tools

### KiCad

KiCad editors use:

- top toolbars for file/zoom/edit actions;
- left vertical toolbar for display/view toggles;
- right vertical toolbar for drawing and design tools;
- context menus and a large hotkey system.

The toolset changes by editor. The drawing tools are always visible on the right, while infrequent operations live in menus/dialogs.

KiCad source confirmation: `SCH_EDIT_FRAME` adds `TopMainToolbar`, `LeftToolbar`, `RightToolbar`, canvas, hierarchy, properties, selection filter, design blocks, remote symbols, net navigator, search, and message panes. `PCB_EDIT_FRAME` adds top main/auxiliary toolbars, left/right toolbars, Layers/Appearance, selection filter, properties, net inspector, search, constraints, canvas, and messages.

### Fusion Electronics

Fusion uses a document toolbar plus a bottom Navigation bar. Many navigation tools are persistent, while others change by document type. Commands are grouped by design task rather than by file format.

### Shapr3D

Shapr3D keeps a minimal top bar and relies on command search (`Ctrl+F`/`Cmd+F`), direct manipulation, adaptive tool menus, and a compact set of visible controls. Complexity appears only after the user chooses a tool.

### Altium/EasyEDA

Altium uses ribbons/menus plus context-sensitive editor toolbars and panel actions. EasyEDA uses a top menu, context-sensitive top toolbar, fixed tab row, right-click tab actions, and configurable shortcuts/toolbars.

### PCBai implication

A professional CAD app needs both:

1. a small always-visible toolbar for view/edit/check actions; and
2. a searchable command palette for everything else.

Do not put every action in the top bar. Context-sensitive actions should follow the active canvas: schematic actions in schematic, routing/placement/DRC actions in PCB, camera/model actions in 3D.

## 3. Left tree, right inspector, bottom console/messages

### KiCad Schematic Editor

Documented UI regions:

1. top toolbars;
2. properties panel;
3. schematic hierarchy navigator;
4. selection filter;
5. message panel and status bar;
6. left display toolbar;
7. right drawing toolbar;
8. editing canvas.

Source code shows the hierarchy navigator, properties panel, selection filter, design blocks, remote symbols, net navigator, search pane, and message panel as separate AUI panes.

### KiCad PCB Editor

Documented/source-confirmed panes include:

- Layers/Appearance panel;
- Selection Filter;
- Properties;
- Net Inspector;
- Search;
- Constraints;
- message panel/status bar;
- central canvas.

The PCB left side is layer/net visibility and filtering; the right side is object properties; bottom is messages/status.

### Fusion

Fusion has persistent panels on left/right/bottom. They can stack in expandable sections or become tabs in one panel. This matters in dense designs because the user needs component, library, inspection, and synchronization information without losing the canvas.

### Altium

Altium treats panels as essential productivity infrastructure. Projects is docked left at startup; Panels button opens others. Navigator uses the connectivity model to browse documents, components, buses, nets, pins, and PCB objects.

### EasyEDA

EasyEDA uses the left panel for projects/workspaces/libraries and the bottom panel for recent items/library content. Inside editors, project trees/filtering/properties are contextual.

### PCBai implication

PCBai should use this invariant:

- **Left browser:** project files/sheets, design hierarchy, nets, layers, parts, findings.
- **Center:** document tabs/canvas.
- **Right inspector:** numeric properties and journal-backed edits for the selection.
- **Bottom:** messages/findings/journal/console, collapsible but always one shortcut away.

This is common across KiCad, Fusion, Altium, and EasyEDA. It is not a copy of any one product.

## 4. Schematic, PCB, 3D views and cross-probing

### KiCad

Schematic and PCB are separate integrated editors over the same project. KiCad explicitly supports bidirectional cross-probing:

- symbol/pin in schematic ↔ footprint/pad in PCB;
- component selection in 3D ↔ schematic/PCB;
- net highlighting from either editor;
- optional center/zoom and flash behavior.

The PCB editor includes an interactive router, DRC, net inspector, 3D viewer, and manufacturing exports.

### Fusion

Fusion's umbrella document keeps schematic/2D/3D synchronized. Cross-selection is now default: selecting an asset in schematic selects it in 2D PCB and vice versa. Tabs can be undocked so schematic and PCB are visible side by side.

### Altium

Altium supports full cross-probing for documents, components, buses, nets, and pins/pads. It encourages split vertical/horizontal views or dragging a document tab to another monitor. Navigator uses the design connectivity model and keeps navigation history.

### EasyEDA

EasyEDA cross probe uses unique component IDs, pad numbers, and net identity. It supports schematic↔PCB probing, highlighting nets across pages, split/tiled windows, and separate windows.

### PCBai implication

Cross-probing is not optional polish; it is a core CAD expectation. PCBai must have a shared selection model keyed by reference, pin, and net. Selecting in schematic, PCB, 3D, parts, or a findings list must update the same selection and inspector. Where KiCanvas cannot emit pad/net detail, use the DesignGraph as the authoritative mapping and degrade honestly.

## 5. Keyboard, mouse, trackpad, and pen navigation

### KiCad

KiCad has extensive configurable hotkeys and mouse/touchpad preferences. Canvas zoom/pan behavior is editor-specific and can be customized. It also supports SpaceMouse preferences.

### Shapr3D

Shapr3D treats navigation input as a first-class preference. Navigation Presets map mouse, trackpad, touch, and pen input differently and show the user a visual breakdown. Shortcuts cover undo/redo, selection filters, command search, file actions, standard views, view rotation, and visibility.

Important pattern: do not force one input ideology. Provide a sensible default and presets for CAD users.

### Fusion/Altium/EasyEDA

All three support conventional CAD zoom/pan/orbit interaction and document tab/split workflows. Altium and EasyEDA emphasize right-click context actions; Shapr3D minimizes modeless chrome.

### PCBai implication

Desktop defaults:

- wheel/pinch: zoom;
- middle-drag or space-drag: pan;
- right-click: context menu;
- box select: left drag on empty canvas;
- `Esc`: clear selection/cancel;
- `Ctrl/Cmd+Z` / `Ctrl+Shift+Z` or `Ctrl+Y`: undo/redo;
- `Ctrl/Cmd+K`: command palette;
- `Ctrl/Cmd+F`: find in project;
- `1/2/3`: schematic/PCB/3D workspace switching when not editing text;
- `Shift+X`: cross-probe selection, matching an EDA convention familiar to EasyEDA users without copying trade dress.

## 6. DRC/ERC, library/parts browser, export/manufacture

### KiCad

DRC/ERC are integrated editor functions with results presented as inspectable violation objects, not just log text. PCB editor includes fabrication outputs; schematic editor includes BOM and plot exports. KiCad 10/11 project manager adds jobsets for repeatable output tasks.

### Fusion

Fusion synchronisation and manufacturing outputs follow the same document model. Panels support inspection of dense designs; 2D/3D outputs derive from synchronized data.

### Altium/EasyEDA

Altium uses panels and the dynamic connectivity model to inspect/navigation-validate design state. EasyEDA closely integrates library lookup, device placement, JLCPCB ordering, and tabbed manufacture outputs.

### PCBai implication

PCBai's difference should be orderability evidence, not a separate alien workflow. ERC/DRC findings, parts stock/provenance, rotation/package checks, gate readiness, and release validation belong in the same bottom/side inspection system. The export flow should feel like a CAD manufacturing job: select outputs → validate → inspect reports → release package.

## 7. Onboarding, empty states, undo/redo, autosave

### KiCad

First launch asks how to initialize settings and can import prior major-version settings. Project manager documentation covers backups/autosave. Editors provide conventional undo/redo and file recovery behaviors.

### Shapr3D

Dashboard/recent projects make the empty state simple. The modeling space keeps project name/sync visible and undo/redo in the top bar. Shapr3D demonstrates that a professional app can explain itself through hierarchy and restraint rather than long onboarding text.

### Fusion/EasyEDA

Fusion starts from an umbrella design and makes linked document state visible. EasyEDA start page combines quick creation, recent design, library access, and fixed Start tab.

### PCBai implication

PCBai desktop onboarding should be:

1. Home screen with New board, Open KiCad project, recent projects, examples/gallery.
2. First-run environment card: KiCad detected/missing, parts snapshot date, MCP/agent host status.
3. No fake guided tour. Every action opens real local files.
4. Autosave/journal status visible in the top bar; crash recovery offers the last journal/project state honestly.
5. Undo/redo history is a first-class bottom-panel tab backed by the command journal.

## Patterns PCBai should adopt

| Pattern | Evidence | PCBai decision |
|---|---|---|
| Home/recent shell | Shapr3D dashboard, EasyEDA start page, KiCad project manager | Add a desktop Home workspace before project tabs |
| Umbrella project state | Fusion Electronics Design document | Treat schematic/PCB/3D/parts/gate as synchronized views of one KiCad project |
| Central document tabs | Fusion, Altium, EasyEDA | Replace deep navigation rail with document/workspace tabs |
| Left project/design browser | KiCad hierarchy, Altium Projects/Navigator, EasyEDA project/library | Implement left browser with Files, Design, Nets, Layers, Parts |
| Right properties inspector | KiCad/Altium persistent properties | Keep journal-backed inspector always beside canvas |
| Bottom findings/history | KiCad message panel, Altium panels, professional consoles | Implement bottom panel with Messages, Checks, Journal, Agents |
| Cross-probe | KiCad, Fusion, Altium, EasyEDA | Implement shared ref/pin/net selection across schematic/PCB/3D/findings |
| Command search + minimal toolbar | Shapr3D/Fusion | Keep visible toolbar small; palette exposes all commands |
| Navigation presets | Shapr3D | Provide default plus KiCad-style/CAD-style presets later |
| Panel rearrangement | Altium/Fusion | Support collapse/resize first; docking can wait |

## Anti-patterns to avoid

- A marketing-style dashboard as the main editor.
- Separate pages that lose selection when switching schematic ↔ PCB ↔ 3D.
- Raw file paths/JSON as primary UI.
- Modal wizard flows for normal editing.
- Hidden synchronization state: users must know whether schematic/PCB outputs are current.
- Copying proprietary icons, exact layouts, color systems, or trade dress.
