# ADR 0010: Schematic hierarchy threshold counts physical components

Status: accepted

Date: 2026-12-10

## Context

Run 2 requires one schematic sheet up to about 40 symbols and hierarchical sheets above that. Generated schematics contain three different kinds of symbol instances: physical components, power/flag symbols, and mechanical helper symbols. Counting every power symbol would push even moderate designs across the threshold without reflecting the cognitive load that the threshold is meant to control.

## Decision

The hierarchy threshold is counted using physical BOM components, not power symbols, `PWR_FLAG` symbols, or no-connect markers. The current ESP32-S3 example has 27 physical components and therefore remains on one sheet. Hierarchical sheet generation is implemented for designs above about 40 physical components: the root sheet contains per-block sheet symbols, while non-power interface nets cross the hierarchy as sheet pins and hierarchical labels.

## Consequences

This interpretation keeps the threshold tied to user-visible circuit complexity. It is a decision PCBai owns, not a KiCad rule. If real use shows that dense power-symbol annotations make a sheet hard to read before 40 physical components, the threshold can be lowered or changed to a mixed complexity metric.
