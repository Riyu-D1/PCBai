# ADR 0020: Productization keys, telemetry, and updates

Status: Accepted as a design direction, 2026-12-10. Implementation is deliberately deferred.

## Context

Part D requires product groundwork without implementing accounts, billing, licence keys, telemetry, deployment, or publishing. The design must be offline-first because PCBai's current value is local KiCad automation. It must also respect that the owner is a minor: production signing keys, payment accounts, and legal contracts need a guardian-owned entity before use.

## Decision

### Licence keys

When paid editions are eventually implemented, use an Ed25519-signed JSON licence key.

Conceptual payload:

```json
{
  "key_id": "lic_...",
  "edition": "pro",
  "seats": 1,
  "licensee_id": "customer-or-team-id",
  "issued_at": "2027-01-01T00:00:00Z",
  "not_before": "2027-01-01T00:00:00Z",
  "expires_at": "2028-01-01T00:00:00Z",
  "offline_grace_days": 7,
  "revocation_list_url": "https://licenses.example.com/revocations.json"
}
```

Rules:

1. Canonicalize the JSON payload exactly once, then sign the bytes with Ed25519. The public key is embedded in the desktop app; the private key stays offline under the guardian/entity's control.
2. The key contains edition, expiry, and seat fields. It must not contain a person's email, project names, file paths, or payment data.
3. Validation is local. Community features never require a key.
4. Online refresh may fetch a signed revocation list from `revocation_list_url`. If the user is offline, an unexpired key keeps working for a maximum seven-day grace period for paid-only convenience features.
5. A revoked key disables only future paid convenience use after the grace period; it must never prevent opening, reading, writing, or exporting the user's KiCad project files.
6. Clock rollback, malformed keys, wrong editions, seat overflow, expiry, revocation-list failure, and offline grace need tests before launch.

This ADR does not implement key parsing or enforcement.

### Telemetry

Telemetry remains off and unimplemented. If ever added, it is opt-in only, never opt-out.

Permitted event examples:

- `app_started` with app version, operating-system family, and install UUID;
- `command_completed` with command name, duration bucket, success/failure, and edition;
- `gate_completed` with counts of blockers/errors/warnings and snapshot age bucket;
- `update_check_completed` with update channel and result.

Forbidden content:

- file contents or diffs;
- project names, file names, directory names, reference designators, net names, or part numbers;
- supplier secrets, API keys, licence private keys, or bearer tokens;
- exact timestamps fine enough to reconstruct work habits beyond the event time needed for support;
- screen captures, prompt text, generated firmware text, or LLM conversations.

Every event must be visible in a local telemetry log before transmission. The setting must say exactly where events go. Community use must not depend on accepting telemetry.

### Update channel

Desktop updates, if shipped, should use the Tauri updater design:

1. Signed update artifacts, with the public key in app configuration and the private key offline.
2. HTTPS update endpoints returning a small signed-version manifest for `stable` first and optionally `beta` later.
3. Reject unsigned, wrongly signed, wrongly versioned, or downgraded artifacts. Enable the updater's signed-version requirement once all supported releases carry versioned signatures.
4. Never update while a mutation is being applied. Check at launch or from Settings; download in the background only after the user asks.
5. Windows/macOS signing and notarisation are distribution concerns separate from the Tauri artifact signature. Both are required for a low-friction desktop product.

This ADR does not implement an updater endpoint or publish any release.

## Consequences

- The immediate code surface is only a central `edition` value (`community`) and an empty feature registry.
- Future paid features have a clear offline-first constraint before implementation starts.
- Deferring implementation avoids creating accounts, billing, key infrastructure, or telemetry before the legal owner and trust milestones exist.

## Alternatives considered

- **Server-side licence checks only:** simpler enforcement, but violates offline-first use and makes a local tool depend on a service.
- **Opt-out telemetry:** more data sooner, but inappropriate for a tool that reads proprietary hardware projects.
- **Unsigned GitHub release updates:** cheaper, but update integrity would depend entirely on the transport/account rather than artifact signatures.
