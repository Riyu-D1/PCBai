# Open questions for Riyu

PCBai is being built autonomously; these are non-blocking decisions/questions.

1. Should the first release target Python 3.10+ as a compatibility floor while documenting 3.12 as the primary supported version? The current cloud image ships Python 3.10, although KiCad itself is 10.0.8.
2. For the initial ESP32-S3 example, is a hand-verified subset of Basic/Preferred LCSC parts acceptable when stock data is frozen fixture data? The implementation will label fixture data clearly.
3. Should generated example `order/` artifacts remain CI artifacts only (current assumption), rather than committed binaries?
4. Are you comfortable with MIT licensing for all original PCBai code, with GPL/AGPL tools only invoked externally?
5. Any preference for the initial web visual style beyond the compact technical dashboard implied by the product?
