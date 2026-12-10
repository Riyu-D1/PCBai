# ADR 0006: Journal inverse commands, not snapshots, for undo

Status: accepted

Date: 2026-12-09

## Context

Agents and humans need safe recovery from failed mutations. Whole-file snapshots are easy but destructive when independent later work exists. KiCad project mutation needs an auditable command history that identifies actor, intent, and result.

## Decision

Represent mutations as commands with preconditions, forward application data, inverse data, actor, timestamp, and result. Undo replays inverse commands in reverse order. Failed commands are journaled without inverses. External side effects are not undoable and therefore require explicit human approval before execution.

## Consequences

Positive: selective undo, explainable history, and a clean boundary between local file mutation and irreversible external action.

Negative: every command type must implement and test inverse behavior. Some complex transformations may initially be disallowed until reliable inverses exist.
