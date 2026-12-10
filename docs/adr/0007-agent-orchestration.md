# ADR 0007: Agents propose; the core engine writes

Status: accepted

Date: 2026-12-09

## Context

PCBai is intended to support manager, hardware, coder, cost, firmware, and reviewer agents. Multiple agents editing KiCad files concurrently would corrupt ordering, UUIDs, and review accountability. The pcb-agent-workflow research also recommends a single writer and read-only reviewers.

## Decision

All project mutation goes through the core engine's command interface. Agents receive role-scoped tools that produce proposed commands or reviews. A manager role may sequence work, but it does not bypass validation. Human approval is mandatory for fabrication release, ordering, credentials, payment, and communication with manufacturers.

## Consequences

Positive: serialized writes, clear audit trails, safer concurrency, and enforceable authority boundaries.

Negative: orchestration can be slower than direct editing. Tool schemas must make failure modes explicit so agents do not work around the boundary.
