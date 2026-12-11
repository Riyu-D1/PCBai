"""Invertible, journaled commands for KiCad project mutation."""

# Backwards-compatible alias: the legacy name for the schematic-only property
# command is still exported next to the generic set_field command.
from .base import (
    COMMAND_TYPES,
    BaseCommand,
    CommandError,
    SetSymbolPropertyCommand,  # noqa: E402
    command_from_record,
)
from .component import (
    AddComponentCommand,
    AssignLcscCommand,
    ClearLcscCommand,
    LabelCommand,
    RemoveComponentCommand,
    SetDnpCommand,
    SetFieldCommand,
    SetFootprintPropCommand,
    SetValueCommand,
    SwapPartCommand,
    WireCommand,
)
from .generation import GenerateProjectCommand
from .journal import JournalError, apply_command, read_journal, undo_command, undo_last
from .library import ImportLcscLibraryCommand as ImplementedImportLcscLibraryCommand
from .pcb import (
    AddTrackCommand,
    AddViaCommand,
    AddZoneCommand,
    FlipFootprintCommand,
    MoveFootprintCommand,
    RefillZonesCommand,
    RotateFootprintCommand,
    SetOutlineCommand,
    SyncPcbCommand,
)
from .pcb import RouteNetCommand as ImplementedRouteNetCommand

ImportLcscLibraryCommand = ImplementedImportLcscLibraryCommand
RouteNetCommand = ImplementedRouteNetCommand

__all__ = [
    "COMMAND_TYPES",
    "AddComponentCommand",
    "AddTrackCommand",
    "AddViaCommand",
    "AddZoneCommand",
    "AssignLcscCommand",
    "ClearLcscCommand",
    "BaseCommand",
    "CommandError",
    "FlipFootprintCommand",
    "GenerateProjectCommand",
    "ImportLcscLibraryCommand",
    "JournalError",
    "LabelCommand",
    "MoveFootprintCommand",
    "RefillZonesCommand",
    "RemoveComponentCommand",
    "RotateFootprintCommand",
    "RouteNetCommand",
    "SetDnpCommand",
    "SetFieldCommand",
    "SetFootprintPropCommand",
    "SetSymbolPropertyCommand",
    "SetValueCommand",
    "SetOutlineCommand",
    "SyncPcbCommand",
    "SwapPartCommand",
    "WireCommand",
    "apply_command",
    "command_from_record",
    "read_journal",
    "undo_command",
    "undo_last",
]
