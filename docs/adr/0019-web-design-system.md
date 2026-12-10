# ADR 0019: Tokenized local design system instead of a second UI framework

Date: 2026-12-10
Status: accepted

## Context

Run 2 requires the web app to look like a maintained product rather than a collection of browser-default debug pages. The brief permits Tailwind and Radix, but the existing app is small, local-first, dependency-conscious, and already uses ordinary React components. Adding both a utility CSS framework and a behavior primitive library would create a second styling system and increase install/build surface for limited benefit.

## Decision

Use one tokenized design system in `packages/web/src/index.css` plus a small internal component library in `packages/web/src/ui/`. Use Lucide React for icons. Keep semantic native inputs, selects, buttons, tables, and dialogs where practical, styled by the same tokens, because they preserve keyboard behavior, form validation, and existing Playwright selectors. Light and dark themes are data-theme variants of the same token set.

The system is documented in `docs/design/system.md`. New screens must use the internal primitives or the shared tokenized control styles; they must not introduce another visual language or one-off palette.

## Consequences

Positive: small dependency surface, consistent theming, accessible native behavior, and code a solo maintainer can inspect without learning a framework-specific design system.

Negative: PCBai owns more CSS than a Tailwind/Radix implementation would. Complex future overlays may still justify Radix, but only as a deliberate addition inside this design system rather than as a parallel styling approach.
