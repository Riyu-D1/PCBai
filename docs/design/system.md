# PCBai web design system

PCBai is a dense engineering workspace, not a marketing dashboard. The interface favors legible evidence, stable geometry, and direct manipulation of the KiCad project. The design system is implemented in `packages/web/src/index.css` and the small internal component library in `packages/web/src/ui/`.

## Tokens

### Typography

- Font stack: system sans (`Inter` when locally installed, then platform UI fonts).
- Monospace: platform monospace for specs, identifiers, journal commands, and machine-generated evidence.
- Scale: 11 px metadata/eyebrow, 12 px labels and dense table text, 13 px controls/table body, 14 px application body, 15 px card/page emphasis, 16 px section headings, 22 px page titles and primary metrics.
- Use sentence case. Do not use all caps except short metadata labels.

### Spacing and radius

Spacing tokens are multiples of 4 px: 4, 8, 12, 16, 20, 24, 32. Component padding is normally 12–16 px; workspace gutters are 20 px. Radius is 6 px for controls and table-like containers, 10 px for cards, 14 px only for large surfaces.

### Color and contrast

Both themes use neutral blue-grey surfaces and a restrained cyan-blue accent. Status colors are semantic and always paired with text or icons, never color alone.

Measured contrast ratios on their normal backgrounds:

| Token pair | Light | Dark |
|---|---:|---:|
| primary text / surface | 16.45 | 14.04 |
| secondary text / surface | 6.46 | 8.54 |
| tertiary text / surface | 4.76 | 5.37 |
| accent / surface | 5.81 | 7.54 |
| active navigation text / soft accent | 7.63 | 7.67 |
| success text / soft success | 5.25 | 7.19 |
| warning text / soft warning | 5.22 | 6.92 |
| danger text / soft danger | 5.45 | 5.96 |

All normal-sized text pairs meet WCAG AA 4.5:1. Viewer canvases keep their KiCanvas rendering colors; surrounding UI still uses these tokens.

### Elevation

Most surfaces are flat with a 1 px border. `shadow-sm` separates cards subtly. `shadow-md` is reserved for drawers, dialogs, command palette, and toasts. Do not layer multiple shadows for decoration.

## Layout grid

- Application shell: 236 px left rail plus a fluid workspace.
- Top bar: 58 px, fixed within the application shell.
- Workspace: fluid width, 20 px padding. Document-like pages use a maximum content width of 1120 px.
- Viewer routes (Schematic, Board, 3D) fill the available viewport; the page itself does not scroll around the canvas. Inspectors are right-side panels.
- Below 920 px the rail collapses to icons and split views stack.

## Component inventory

Implemented primitives:

- `Button`: primary, secondary, ghost, danger; medium and small sizes.
- `Input`, `Textarea`, `Select`, `FieldLabel`: styled form controls. Native controls are deliberately retained for keyboard, autofill, form-validation, and test compatibility; their appearance is tokenized rather than browser-default.
- `Card` and `CardHeader`: bordered evidence containers.
- `Pill` and `statusTone`: compact status representation.
- `StateBlock`: shared empty/loading/error frame.
- `PageHeader`: eyebrow, title, explanatory subtitle, and actions.
- `formatDateTime`, `basename`, `formatParams`: consistent human-readable values.
- Command palette: overlay dialog with keyboard-first project-wide search and commands.
- Drawer: right-side alternatives/inspector detail surface.
- Toast: transient action feedback.
- Table: dense evidence rows with uppercase metadata headers and row hover.
- Empty/loading/error states: every asynchronous screen uses the shared state components.

No second styling system is introduced. Legacy `.card`, `.badge`, and `.state-box` class names are aliases of the same tokenized visual language while screens are migrated.

## Iconography

One icon set: Lucide (`lucide-react`, ISC license). Icons are 15–16 px in controls and navigation, accompanied by visible text labels or accessible labels. They are navigational affordances, not illustrations.

## Motion

Motion is restrained and functional: 120 ms control/state transitions, one-pixel hover lift on buttons, no looping animation, no parallax, and no decorative animation. `prefers-reduced-motion` reduces transitions/animations to effectively zero.

## Interaction and accessibility rules

- Every interactive element is keyboard-focusable and has a visible `:focus-visible` ring.
- Controls have labels or `aria-label`s.
- Status uses text as well as color.
- Exact timestamps are available in tooltips where dates are humanised.
- Filesystem paths are not primary card content. Show project/file names and expose the full path in a tooltip or Settings.
- Raw JSON is not user-facing. Structured command parameters are summarised by `formatParams`.
- Viewer keyboard shortcuts must not fire while focus is in an editable control.

## Theming

The theme is stored in `localStorage` as `pcbai-theme` and applied to `document.documentElement.dataset.theme`. System preference is only the initial default. Light and dark are equally supported product modes; screenshots are captured for both.
