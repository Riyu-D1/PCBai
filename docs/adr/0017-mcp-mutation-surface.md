# ADR 0017: MCP mutation surface includes journal reads and zone refill

## Status

Accepted on 2026-12-10.

## Context

The first separate-agent MCP evaluation reached zero unrouted items but could not finish the gate because copper-zone fills were stale. The only routing-related MCP operation was `route_run`, which replaces existing copper and is therefore unsafe as a zone-refill shortcut. The same evaluation also showed that agents needed journal evidence but had no read-only MCP journal operation, while documentation sometimes made CLI commands look like MCP tools.

## Decision

Expose `journal_read` as a read-only MCP tool and `refill_zones` as one journaled, undoable PCB command. Keep zone refill separate from autorouting: `route_run` remains the explicit operation that replaces copper and reroutes a generated board. Document that `add_component` is schematic-only and that generated-project block additions should update the spec and regenerate a copy or approved overwrite target rather than pretending netlist synchronisation exists.

## Consequences

Positive: MCP-only agents can inspect mutation evidence and complete manual PCB edits without bypassing the journal or abusing autorouting. Tool semantics are explicit enough for a host agent to choose the safer operation.

Negative: incremental schematic-to-PCB synchronisation is still absent; agents must regenerate generated projects for block-level additions. Zone refill depends on KiCad's external `pcbnew` Python module, so clean environments need system-site-package or equivalent setup.
