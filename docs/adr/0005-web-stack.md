# ADR 0005: Local FastAPI plus React/TypeScript web app

Status: accepted

Date: 2026-12-09

## Context

PCBai needs a local visual interface for reviewing findings, parts fit, generated outputs, and release evidence. Browser KiCad viewers such as KiCanvas are TypeScript ecosystem components. The core engine is Python and must remain independent of UI framework choices.

## Decision

Expose core use cases through a local FastAPI service. Build the web UI as a local React/TypeScript application using Vite and pnpm. Browser rendering is a review aid only; KiCad validation and PCBai's own file parsing remain authoritative for machine decisions.

## Consequences

Positive: typed API responses reuse pydantic-generated shapes, the UI can be tested independently, and visualization dependencies stay out of core.

Negative: local service lifecycle and API versioning add operational complexity. The web app must not become a second orchestration engine.
