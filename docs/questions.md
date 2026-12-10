# Open questions for Riyu

PCBai is being built autonomously; these are non-blocking decisions/questions.

1. Should the first release target Python 3.10+ as a compatibility floor while documenting 3.12 as the primary supported version? The current cloud image ships Python 3.10, although KiCad itself is 10.0.8.
2. For the initial ESP32-S3 example, is a hand-verified subset of Basic/Preferred LCSC parts acceptable when stock data is frozen fixture data? The implementation will label fixture data clearly.
3. Should generated example `order/` artifacts remain CI artifacts only (current assumption), rather than committed binaries?
4. Are you comfortable with MIT licensing for all original PCBai code, with GPL/AGPL tools only invoked externally?
5. Any preference for the initial web visual style beyond the compact technical dashboard implied by the product?
6. Run-2 restricted merge categories: PRs that change README product claims, licence files/categories, or paid/external-service surfaces must remain open even when green unless you explicitly approve merging them. Open restricted PR: [PR #3](https://github.com/Riyu-D1/PCBai/pull/3) (KiCad library licence/provenance additions and JLCPCB rules). Upcoming examples include the exact README status-line correction, JLC parts-provider changes, and licensing/business groundwork.
7. The complete upstream taste-skill media asset pack is about 38 MB. I am not committing it because the repository rule forbids large vendored assets; `.agents/skills/design-taste-frontend` keeps the guidance/scripts/references and one small runtime helper but omits the remaining media assets. Is that acceptable for an engineering application UI, or do you want the full asset pack vendored anyway?
8. Run-2 layout rule exception: ADR 0012 excludes fixed hole/copper geometry inside a single footprint from board-level JLC hole-clearance DRC because the USB-C shell geometry is fixed and measured at 0.1944 mm versus the published 0.2 mm rule. The general 0.2 mm rule still applies across independently placed copper. Is that documented engineering exception acceptable, or should PCBai instead use/modify a different USB-C footprint?
