# ADR 0001: Python core with TypeScript edge packages

Status: accepted

Date: 2026-12-09

## Context

PCBai needs deterministic project mutation, pydantic interchange models, a CLI, MCP server, FastAPI service, React web UI, and optional TypeScript autorouting libraries. Python 3.12 is the documented target, but the compatibility floor is Python 3.10 because some execution environments still provide it.

## Decision

Use Python for `packages/core`, `packages/cli`, `packages/mcp`, and `packages/api`. Use TypeScript only where the ecosystem requires it: the browser app and the optional router bridge. Keep the root compatibility floor at Python 3.10 while CI exercises Python 3.12.

## Consequences

Positive: one deterministic core serves all Python surfaces; Node isolation avoids rewriting autorouting experiments in Python; pydantic models provide typed JSON interchange.

Negative: two toolchains must be tested. Any logic duplicated across Python and TypeScript risks divergence, so the bridge must remain thin and data-driven.
