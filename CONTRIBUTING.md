# Contributing to PCBai

PCBai is an early-stage, safety-conscious hardware tooling project. Contributions must be honest about validation status and must not overclaim manufacturability, electrical correctness, part availability, or hardware testing.

## Ground rules

- Never fabricate stock, prices, supplier capabilities, test results, measurements, or hardware validation.
- Never commit secrets, API tokens, supplier credentials, large databases, datasheets you do not have rights to redistribute, or generated fabrication binaries.
- Keep GPL/AGPL tools outside the Python/JavaScript import graph. Invoke them only as external programs when licensing requires that boundary.
- Treat KiCad files as the source of truth. PCBai models are views and mutation layers over those files.
- A passing software check is not fabrication approval. Release output requires explicit human sign-off.
- Prefer small, deterministic, tested changes over broad cleverness.

## Development environment

Python 3.12 is the documented target, while Python code must remain compatible with Python 3.10. The Node/TypeScript packages use pnpm. KiCad 10 is required for ERC/DRC and KiCad export integration tests.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -U pip
python -m pip install -e packages/core -e packages/cli -e packages/mcp -e packages/api
python -m pip install pytest ruff mypy
```

If Node packages are present:

```bash
corepack enable
pnpm install --frozen-lockfile
```

## Checks

Run the narrowest useful checks first, then broader checks before submitting:

```bash
pytest tests/repo
pytest
ruff check packages tests
mypy
```

For KiCad integration work, run the KiCad workflow locally or in the project container. Do not mark hardware/integration milestones complete unless the exact command was run and its result is recorded truthfully.

## Project mutation rules

- All schematic/PCB mutation belongs behind the core command interface.
- Commands need preconditions, inverse behavior where undo is claimed, actor metadata, and tests.
- Agents must not edit board files outside the single-writer core.
- Unknown supplier fields stay empty or `None`; do not substitute zero, guessed values, or stale data presented as live.

## Documentation expectations

Update documentation when behavior changes. Research claims need source URLs and fetch dates where practical. Architecture diagrams should reflect the implemented boundary, not an aspiration presented as fact.

## Pull requests

A useful PR states:

1. What changed and why.
2. Exactly which checks ran, with commands and outcomes.
3. What remains unverified.
4. Whether any hardware, live supplier, or fabrication claims are being made. Normally the answer should be none.

Do not open or merge changes that require credentials or manufacturer interaction without explicit human direction.
