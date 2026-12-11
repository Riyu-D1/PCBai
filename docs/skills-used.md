# External agent skills installed for run 2

Date installed/read: 2026-12-10.

The run-2 brief said to install relevant external skills under `.agents/skills/` and to record what was used and why. If a skill conflicts with the brief or repository constraints, the brief wins; conflicts are recorded here.

## Installed skill inventory

| Skill | Source | Source commit | Why installed |
|---|---|---:|---|
| `design-taste-frontend` | https://github.com/Leonxlnx/taste-skill/tree/main/skills/taste-skill | `952435f63acece7d2fcb4b4d3c1786c1c43603e0` | UI taste gate for product visual quality: one system, real UI evidence, no generic/templated output, browser-checked results, accessibility and motion discipline. |
| `vercel-react-best-practices` | https://github.com/vercel-labs/agent-skills | `5a37a6329fbad3666c3207392a6a7c0110e92efb` | React data-fetching, rerendering, bundle and rendering performance rules for `packages/web`. |
| `web-design-guidelines` | https://github.com/vercel-labs/agent-skills | `5a37a6329fbad3666c3207392a6a7c0110e92efb` | Web interface/accessibility review checklist for rebuilt screens. |
| `vercel-composition-patterns` | https://github.com/vercel-labs/agent-skills | `5a37a6329fbad3666c3207392a6a7c0110e92efb` | Component-library composition without boolean-prop proliferation. |
| `python-pro` | https://github.com/sickn33/agentic-awesome-skills | `2bca02e09c507dde1d94a2b1393deecd528d1218` | Modern Python/ruff/mypy/pytest review guidance for core and CLI work. |
| `fastapi-pro` | https://github.com/sickn33/agentic-awesome-skills | `2bca02e09c507dde1d94a2b1393deecd528d1218` | FastAPI concurrency, validation, SSE/file-watch, and API-design review guidance. |
| `code-review-checklist` | https://github.com/sickn33/agentic-awesome-skills | `2bca02e09c507dde1d94a2b1393deecd528d1218` | Consistent security/functionality/maintainability review of run-2 PRs. |
| `test-driven-development` | https://github.com/sickn33/agentic-awesome-skills | `2bca02e09c507dde1d94a2b1393deecd528d1218` | Failing-regression-first workflow for parser/generator/UI behavior fixes. |
| `playwright-skill` | https://github.com/sickn33/agentic-awesome-skills | `2bca02e09c507dde1d94a2b1393deecd528d1218` | Real browser interaction patterns for click-through verification and screenshot evidence. |
| `ui-a11y` | https://github.com/sickn33/agentic-awesome-skills | `2bca02e09c507dde1d94a2b1393deecd528d1218` | WCAG-oriented accessibility audit checklist for the design system and screens. |

## Browsed but not installed

The `agentic-awesome-skills` index contains thousands of entries. I installed only the Python/FastAPI, testing/review, Playwright, and accessibility skills above because they map directly to this repository. Marketing/SEO, cloud deployment, payment-provider, game-development, and unrelated framework skills were not installed.

From `vercel-labs/agent-skills`, deployment/token/optimization skills tied to Vercel services were not installed because PCBai is local-first and the brief forbids deployment or paid/external service setup.

## Playwright tooling

`packages/web` already uses `@playwright/test` `^1.49.0` and has `pnpm test:e2e`. The separate Playwright skill is installed for browser-automation practice guidance. Before use it may require its own setup step because it ships a standalone executor; project verification should prefer the repository's pinned `@playwright/test` dependency so CI and local runs use the same browser automation stack.

## Schematic-layout reference studied

For run-2 A2 I studied `John-owo/pcb-agent-workflow` `skills/readable-schematic-layout/` locally at `/tmp/pcb-agent-workflow` (MIT upstream). Conventions applied: positive rails point upward and GND downward, power rails use power symbols rather than ordinary labels, real wires connect local circuitry, labels are reserved for interface/cross-block signals, decoupling sits beside power pins, and visual inspection supplements ERC/netlist comparison. No prose or file content was copied into PCBai.

## Conflicts and deviations

1. **taste-skill asset pack size:** the complete upstream `taste-skill` includes roughly 38 MB of `assets/` media. Committing that pack would conflict with the PCBai rule against large vendored assets/binaries. The installed copy keeps `SKILL.md`, scripts, library metadata, text references, and the small runtime helper `assets/effects/fx.js` required by those scripts, but omits the remaining media-heavy asset pack. Consequence: its guidance/checklists and token scripts can run, but asset-dependent marketing-page gates cannot be run as-is. That is acceptable here because the deliverable is a dense local EDA application, not a marketing website.
2. **taste-skill marketing-page rules:** rules such as “one section per screen”, photographic heroes, footer credits, and page-type metadata are written for public company/landing pages. They conflict with a multi-panel engineering workspace where the brief requires left-rail navigation, viewport-filling viewers, inspectors, and no page scroll. Those landing-page-specific rules will not be applied literally. The parts that do apply — one design system, real UI evidence, no placeholders, readable copy, keyboard/focus/motion discipline, contrast, browser inspection, and no generic templated look — will be applied and cited in UI PRs.
3. **python-pro version framing:** it emphasizes Python 3.12+, while PCBai's compatibility floor is Python 3.10. The repository requirement wins; modern typing/tooling guidance is used only where valid on Python 3.10.
4. **fastapi-pro production-service guidance:** authentication/RBAC/cloud/scaling guidance is mostly irrelevant to a local single-user API. Applicable parts are typed responses, validation, concurrency correctness, SSE, error handling, and tests.
5. **playwright-skill default visible browser:** the repository's CI uses headless browser automation. Local interactive investigation may use visible Chromium, but committed CI scripts remain headless and deterministic.

## Rules that must be cited in UI PRs

When a PR changes web UI, its description should cite which of these were applied:

- taste-skill: one design system, real UI evidence, no placeholder/raw-data panels, browser inspection, focus/contrast/motion discipline.
- Vercel web-design-guidelines: semantic controls, keyboard access, labels, accessible states.
- Vercel React best practices: no avoidable waterfalls, deduplicated client fetching, stable dependencies, deferred expensive rendering where needed.
- ui-a11y: WCAG 2.2 AA contrast, keyboard/focus, target size, reduced motion, labels/errors.

## Part D product groundwork

No additional external skill was installed for licensing/product groundwork. The pricing and packaging claims in `docs/business/licensing-plan.md` and `docs/desktop/tauri-spike.md` were checked directly against vendor documentation on 2026-12-10 because marketing/pricing skills would not be primary evidence. Existing repository constraints still forbid paid accounts, deployment, publishing, credentials, and telemetry implementation.

## Run 3 CAD desktop research

`design-taste-frontend` was invoked for the desktop UX work. Its landing-page-specific rules are still not applied literally to a multi-panel CAD workspace, but its applicable constraints are carried into `docs/desktop-ux.md`: one coherent system, real project/UI evidence instead of marketing placeholders, keyboard/focus/contrast discipline, restrained motion, and browser-verified screenshots rather than mock claims. `docs/ux-research.md` is based on primary CAD/EDA documentation and KiCad source, not on copying proprietary product assets or trade dress.


## Run 3 CAD workspace implementation

`vercel-react-best-practices` was invoked before the React workspace-shell implementation. Applied guidance: keep the existing screens rather than rewriting them, hoist only shared selection/workspace state, use route-driven workspace switching, avoid duplicate data-fetching where existing screen loaders already own domain data, and validate dense UI behavior in a real browser. `design-taste-frontend` constraints from the research phase were applied through the layout itself: one coherent visual system, real project data in every panel, restrained chrome, keyboard/focus discipline, honest empty states, and light/dark browser screenshots rather than mockups. `playwright` browser validation was performed by the testing agent and recorded in `docs/progress.md`.

## Run 3 schematic/PCB synchronization

`python-pro` and `test-driven-development` were invoked for the file-based synchronization work. Applied guidance: preserve KiCad's file format exactly, add regression tests before behavior changes, model undo as full file restoration where one command can rewrite several artifact classes, and keep external KiCad behavior behind subprocess/file boundaries rather than linking GPL code. `code-review-checklist` guided the self-review for atomic failure behavior, legacy format preservation, cross-platform library lookup, and honest user-facing limitations.


## Run 3 desktop end-to-end validation

`test-driven-development` and `playwright-skill` guidance were applied to the desktop E2E repair: expose the failure through the real Electron webview, identify the behavioral cause rather than masking selectors/timeouts, add focused API/web regressions for ERC/release validation and the 3D missing-artifact reload, then validate the complete user flow end-to-end. The desktop script uses the repository-pinned Playwright dependency rather than the standalone helper so local and future CI behavior stay aligned.


## Run 3 desktop performance validation

`test-driven-development` and `playwright-skill` guidance were applied to the large-board responsiveness evidence: build a deterministic fixture, drive the real Electron webview rather than inferring responsiveness from file parsing, wait for KiCanvas's real load completion signal, record frame timing and graph/API latency, and preserve screenshot plus JSON evidence outside the application workspace.

## Run 3 installed-artifact smoke validation

- `test-driven-development` guided the regression posture, but the installer-smoke work was characterization/integration validation rather than pure test-first development: the first real Linux run exposed the relative AppImage path failure, the workflow was corrected to pass an absolute path, and the same real installed-artifact flow was rerun green. No unit test was manufactured for Electron/OS package installation because the meaningful boundary is the real installer/application process.
- `playwright-skill` guidance was applied to the desktop-webview smoke flow: drive the real installed executable, wait for semantic UI/application states, and assert durable project/API evidence rather than screenshots alone.

## Run 3 KiCad 10 net highlighting

`test-driven-development` guidance was applied by first using the testing agent's real-browser failure as the behavioral regression: the inspector selected GND while the canvas changed by zero pixels. The fix was then validated at the parser/identity layer rather than with a board-specific overlay. `playwright-skill` guidance shaped the durable browser regression in `packages/web/scripts/validate-viewer-interactions.mjs`: drive the real viewer, use pixel evidence for the canvas-only behavior, verify clearing as an exact return to baseline, and preserve screenshots in `docs/screenshots/`.
