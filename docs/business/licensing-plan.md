# Licensing and product plan

Status: plan only, written 2026-12-10. PCBai has no accounts, billing, licence keys, paid edition, hosted service, or telemetry. This is not legal advice.

## Open-core boundary

The current repository — engine, CLI, MCP server, local API, local web app, block library, and agent skills — is MIT-licensed and stays MIT-licensed. MIT means people may use, copy, modify, redistribute, and sell derivatives, including in proprietary products, as long as they preserve the licence/notice. PCBai cannot later “take back” code already published under MIT.

Future paid editions should sell operational value around the open engine, not access to basic KiCad correctness:

| Edition | Audience | Planned paid surface | Explicitly not included now |
|---|---|---|---|
| Community | Solo builders, students, open-source users | The MIT repository: local engine, CLI, MCP, local web app, deterministic blocks, manual snapshot refresh | Accounts, sync, hosted services, licence keys, telemetry, priority support |
| Pro, per-seat | Independent hardware builders who use PCBai weekly | Desktop convenience packaging, automatic live supplier refresh where credentials/terms allow it, verified rotation libraries, expanded verified block libraries, update channel | Team sharing, hosted compute |
| Team | Small hardware teams | Everything in Pro plus accounts/sync, shared review state, team rotation/block libraries, audit history across members, priority support | Enterprise contracts or custom deployment before trust milestones |

Initial pricing hypothesis, to validate only after the trust milestones in `trust-roadmap.md`: Pro at roughly US$12 per seat/month billed annually and Team at roughly US$29 per seat/month billed annually. These are hypotheses, not published prices. The important product rule is that the MIT engine remains useful without paying; payment buys convenience, maintained evidence libraries, collaboration, and support.

## Why open core rather than copyleft PCBai

KiCad is already the free/open editor. PCBai's differentiator should be trustworthy orderability evidence and agent automation. A permissive engine lowers friction for agent hosts, schools, makers, and companies to adopt it. The paid layer must therefore be real work that users already value — maintained supplier data, verified orientation data, collaboration, packaging, and support — rather than artificial restrictions on the local file formats.

## What external GPL/AGPL tools do and do not allow

This is a practical boundary summary, not legal advice.

- **MIT/Apache/BSD/ISC dependencies** may generally be copied or linked with attribution. They permit commercial and proprietary derivatives.
- **KiCad is GPL.** PCBai treats `kicad-cli` as an external program. It executes the CLI, passes files, and reads reports. PCBai must not vendor KiCad code, link KiCad as a library, or derive implementation code from it. Instructions for installing KiCad are fine.
- **Freerouting is GPL.** It is optional and process-isolated in the same way. Do not bundle or modify it in a hosted product without a deliberate licence review.
- **AGPL software would add network-use obligations if modified or incorporated into a hosted service.** PCBai currently vendors no AGPL code. If an AGPL tool is ever used, keep it unmodified and process-isolated unless counsel approves another arrangement.
- **KiCad symbol/footprint libraries are CC-BY-SA 4.0 with the KiCad library exception.** The exception is intended to let people use library data in electronic designs without forcing the whole design under ShareAlike. Redistribution of the library collection itself still carries attribution/share-alike obligations; see `packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md` and `docs/licenses.md`.

## Minor-owner legal prerequisites

Riyu is 16. Before Stripe, paid contracts, app-store accounts, or hosted terms of service, a parent/guardian or guardian-controlled legal entity must own the accounts and contracts. In practice:

1. Do not create Stripe, app-store, cloud billing, or supplier commercial accounts in Riyu's own name while he is a minor.
2. A guardian should review the relevant terms and either hold the account directly or form/own the small entity that holds them.
3. The entity/guardian owns tax registrations, banking, refunds, privacy policy, customer contracts, certificates, and signing keys.
4. Riyu can continue writing MIT code and assigning/contributing it under whatever ownership structure the guardian chooses after legal advice.

No paid account should be created as part of this run.

## Market price comparison

Prices below are public vendor claims checked on 2026-12-10. They are not directly comparable because the products bundle different amounts of editor, AI usage, collaboration, simulation, and support.

| Product | Public pricing observed | Model | Source |
|---|---:|---|---|
| Autodesk Fusion | US$85/month or US$680/year per user for the base Fusion plan | Per-seat subscription for CAD/CAM/CAE/PCB and cloud collaboration | [Autodesk Fusion plans](https://www.autodesk.com/products/fusion-360/overview?plc=F360&tab=subscription&term=1-YEAR), checked 2026-12-10 |
| Altium Develop / Altium Designer | US$1,990/year for the first ECAD author; additional authors US$995/year each | Per-author annual subscription plus workspace | [Altium move/pricing explanation](https://www.altium.com/develop/move), checked 2026-12-10 |
| Flux | Build US$100/month; Pro US$250/month; Teams US$500/month with five seats and US$100/month per additional seat, using the monthly prices rendered by the pricing page | Subscription plus metered AI compute units | [Flux pricing](https://www.flux.ai/p/pricing), rendered page checked 2026-12-10 |
| atopile | Free US$0/month; Pro US$100/month; Max US$400/month, with plans differing mainly in agent usage | Hosted AI-agent subscription | [atopile comparison page citing its plans](https://atopile.io/compare/kicad), checked 2026-12-10 |
| Quilter | No public numeric price; priced per PCB project by unrouted pin count, with enterprise/cloud/self-hosted terms quoted | Project-capacity pricing rather than per-seat CAD licensing | [Quilter pricing](https://www.quilter.ai/pricing) and [product FAQ](https://www.quilter.ai/product), checked 2026-12-10 |

Implication: PCBai should not try to look cheaper than KiCad itself. Its believable paid niche is much narrower: saving time and reducing ordering mistakes for people already using KiCad + JLCPCB + agents. A low Pro price and a team price far below enterprise EDA are consistent with that wedge.

## Product rules

1. Community remains usable offline for the current local workflow.
2. Never gate reading or writing the user's KiCad files.
3. Never gate safety evidence needed to understand an existing design.
4. Paid data products must show provenance and verification state; do not sell mystery tables.
5. Supplier automation must respect supplier API terms and rate limits. Scraped HTML is not a supplier-data product.
6. No telemetry or account dependency may be required for Community use.
7. Keys and billing are deferred until the trust roadmap says users would actually pay.
