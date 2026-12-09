# PCBai CLI

Install the editable packages first:

```bash
pip install -e packages/core -e packages/cli -e packages/api
```

Most commands accept `--json` and return a structured envelope: `ok` plus either `data` or `error`. Backend functions that do not exist yet return explicit `not_implemented` errors; the CLI does not simulate them.

## Everyday commands

```bash
pcbai doctor --json
pcbai init ./my-board --name my-board
pcbai open ./my-board --json
pcbai status ./my-board --json
pcbai check ./my-board --json
pcbai graph ./my-board --json
pcbai pinmap ./my-board --json
pcbai journal ./my-board --json
```

## KiCad-backed commands

These invoke `kicad-cli` as an external process and truthfully report its exit code/report path:

```bash
pcbai erc ./my-board --json
pcbai drc ./my-board --json
pcbai render ./my-board --side top --json
pcbai gerbers ./my-board --json
```

Set `PCBAI_KICAD_CLI` when KiCad 10's executable is not on `PATH`.

## Backend-gated commands

```bash
pcbai parts ./my-board --json
pcbai bom ./my-board --json
pcbai cpl ./my-board --json
pcbai gate ./my-board --json
pcbai spec ./my-board --json
pcbai generate ./my-board --json
pcbai route ./my-board --json
pcbai fab-review ./my-board --json
pcbai library list --json
pcbai undo ./my-board --json
```

These are wired to core backends when present. In a checkout without those algorithms they return structured `not_implemented` errors.

## Release and servers

```bash
pcbai release ./my-board --signoff "Human Name" --json
pcbai mcp
pcbai serve --host 127.0.0.1 --port 8765
```

Release always requires explicit `--signoff`; PCBai never signs off autonomously.
