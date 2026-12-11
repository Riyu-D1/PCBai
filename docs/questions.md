# Open questions for Riyu

PCBai is being built autonomously; these are non-blocking decisions/questions.

1. Should the first release target Python 3.10+ as a compatibility floor while documenting 3.12 as the primary supported version? The current cloud image ships Python 3.10, although KiCad itself is 10.0.8.
2. Should generated example `order/` artifacts remain CI artifacts only (current assumption), rather than committed binaries?
3. Are you comfortable with MIT licensing for all original PCBai code, with GPL/AGPL tools only invoked externally?
4. Any preference for the initial web visual style beyond the compact technical dashboard implied by the product?
5. Run-2 restricted merge categories are resolved for run 2: Riyu explicitly instructed consolidation of PRs #3–#20 in the run-3 brief, and all were merged on 2026-12-11. Future PRs still need explicit owner review for README product claims, licence-category changes, or paid/external-service behavior.
6. The complete upstream taste-skill media asset pack is about 38 MB. I am not committing it because the repository rule forbids large vendored assets; `.agents/skills/design-taste-frontend` keeps the guidance/scripts/references and one small runtime helper but omits the remaining media assets. Is that acceptable for an engineering application UI, or do you want the full asset pack vendored anyway?
7. Run-2 layout rule exception: ADR 0012 excludes fixed hole/copper geometry inside a single footprint from board-level JLC hole-clearance DRC because the USB-C shell geometry is fixed and measured at 0.1944 mm versus the published 0.2 mm rule. The general 0.2 mm rule still applies across independently placed copper. Is that documented engineering exception acceptable, or should PCBai instead use/modify a different USB-C footprint?
8. Rotation-correction licensing deviation: Bouni/kicad-jlcpcb-tools is MIT but downloads matthewlai's GPL-3.0 rotation CSV rather than vendoring MIT-licensed rows. PCBai currently imports only Fabrication-Toolkit's Apache-2.0 rows and records the deviation in ADR 0013. Is that conservative licensing choice acceptable, or do you want a separately licensed/imported data path?
