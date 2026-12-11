# Tauri desktop packaging spike

Status: superseded evaluation, written 2026-12-10 and superseded by the Electron decision in `docs/architecture.md` on 2026-12-11. No desktop package was signed, distributed, published, or wired into product activation.

## Question

Can PCBai's local web app and FastAPI backend become a desktop application without hiding the fact that KiCad files and `kicad-cli` remain the source of truth?

## Evaluated shape

The spike originally favoured Tauri as a thin shell around the existing local product. Run 3 re-evaluated that against renderer consistency and desktop E2E requirements and chose Electron instead; see `docs/architecture.md`. The Tauri shape considered was:

1. Build the React app with `pnpm --filter @pcbai/web build` and embed those static assets in the Tauri shell.
2. Run the Python FastAPI sidecar on localhost with an ephemeral port and per-launch bearer token, exactly as `pcbai serve` does conceptually today.
3. Have the shell open `/app/?token=...` inside the webview rather than asking the user to paste a token.
4. Keep project files outside the application bundle. The desktop app must never copy a KiCad project into hidden application state.
5. Use the existing journal, SSE events, and web routes unchanged. Tauri should add window/menu/update packaging, not a second editing architecture.

The important unknown is Python distribution. A sidecar compiled with PyInstaller or a similar packager is the likely production route, but native extension wheels, KiCad report parsing, and external-tool discovery need per-platform smoke tests. A shell that merely requires the user to install Python first is acceptable for a developer preview but not for the desktop milestone.

## KiCad detection

Do not bundle KiCad in the first desktop product:

- KiCad is large, platform-specific, GPL-licensed, and already has its own installer/update lifecycle.
- PCBai treats it as an external executable and must preserve that process boundary.
- The app should use the existing discovery behavior (`PCBAI_KICAD_CLI`, platform config paths, PATH fallback) and show a designed Settings/onboarding error when `kicad-cli` is absent.
- The Settings screen should show executable path and version, as it already does in the local web app.
- Optional tools such as Freerouting should remain opt-in external executables.

Bundling KiCad can be revisited only with a licence/support review; it is not a shortcut for this spike.

## Signing and notarisation costs

Checked 2026-12-10:

| Platform/channel | Cost and consequence | Source |
|---|---|---|
| macOS outside the App Store | Apple Developer Program is US$99/year; Developer ID signing plus Apple notarisation is needed to avoid Gatekeeper warnings | [Apple Developer Program](https://developer.apple.com/programs/) |
| Windows, Microsoft Store MSIX | Store re-signs the MSIX package after certification, so Microsoft says signing is handled/free for that route | [Microsoft code-signing options](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options) |
| Windows, non-Store | Azure Artifact Signing is documented at roughly US$9.99/month, with SmartScreen reputation still building over time; OV certificates are commonly US$150–300/year in Microsoft's comparison | [Microsoft code-signing options](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options) |
| Update artifacts | Tauri's updater requires signatures; the private key must be protected because losing it prevents publishing updates accepted by existing installs | [Tauri updater signing](https://v2.tauri.app/plugin/updater/) |

Because Riyu is a minor, paid Apple/Azure/Store accounts and certificate ownership must wait for the guardian-owned entity described in `docs/business/licensing-plan.md`.

## Update design consequences

Tauri's updater signs update artifacts independently of OS code signing. That means there are two separate key families:

1. OS identity keys/certificates: prove publisher identity to macOS/Windows.
2. Tauri update signing keys: prove an update artifact is authorized for existing PCBai installs.

The Tauri private key must be offline and backed up under the legal entity. The public key is safe to embed. Update endpoints must use HTTPS and stable/beta channels as described in ADR 0020.

## Implementation risks

- **Python sidecar size and startup time:** PyInstaller-style bundles can be large and trigger antivirus false positives. Measure before choosing.
- **Port/token lifecycle:** the shell must shut down the API sidecar when the last window closes and must not reuse a token across installs.
- **External process detection:** Windows/macOS path discovery needs real-machine tests, not only unit tests.
- **Long-running operations:** generation/routing/gate runs need cancellation semantics that survive window reloads.
- **Updater trust:** key loss or insecure endpoint design would be worse than no updater.
- **License boundary:** embedding permissive web dependencies is routine; bundling GPL executables is a separate decision and is rejected for the first package.

## Spike outcome

A local development package was not built in this run. The thin Tauri shell itself is probably a sub-day task, but the package would either depend on a preinstalled Python/PCBai environment (not a real desktop product) or require a per-platform Python sidecar validation matrix (larger than this documentation spike). Since the trust roadmap puts desktop packaging after owner-board and outside-user evidence, the correct decision is to record the architecture now and implement it only when milestone 3 is reached.

## First implementation checklist when milestone 3 starts

1. Create a throwaway Tauri shell that embeds `packages/web/dist` and spawns the Python API sidecar.
2. Verify open/create/edit/undo/DRC/gate against a real KiCad project on Linux.
3. Repeat on clean macOS and Windows machines with only KiCad installed.
4. Measure cold start, bundle size, memory use, and sidecar shutdown.
5. Only then add update configuration, OS signing, and notarisation through guardian-owned accounts.
