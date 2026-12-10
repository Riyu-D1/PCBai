# ADR 0012: Fixed intra-footprint hole geometry is excluded from board-level hole clearance

Status: accepted

Date: 2026-12-10

## Context

The vendored USB-C receptacle footprint (`USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal`) has fixed shell geometry whose NPTH drill edge is measured by KiCad as 0.1944 mm from fixed copper pads in the same footprint. JLCPCB's published hole-to-copper minimum encoded in PCBai is 0.2 mm, so exact enforcement produces four violations on an otherwise clean board. The pads and holes cannot move independently in board layout, and editing the vendored footprint coordinates would silently misrepresent the upstream component footprint.

## Decision

The 2-layer custom hole-to-copper rule applies when the two compared items have different parent footprints, and always applies to board-owned items whose parent reference is empty. Fixed geometry inside one footprint is therefore not re-adjudicated as a board-placement decision. This uses KiCad 10's `A.Parent` / `B.Parent` support. The published 0.2 mm minimum still applies to holes relative to independently placed board copper, other footprints, tracks, vias, and zones.

## Consequences

Generated examples can use the real USB-C footprint without weakening the general fabrication rule. The trade-off is real: a defective footprint could hide an intra-footprint hole/copper problem from board DRC. Footprint review therefore remains necessary when adding or updating vendored footprints, and this exception is documented rather than silently encoded.
