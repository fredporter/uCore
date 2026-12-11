# K15 — BitChat as normal messaging/networking with optional mission intake

Card `2bff7` (K15 / K04) · bounded local pass, 2026-12-11 · pinned base
`2cadf094bbaa6aac9d1fb5beb2e765eec8c529a1`. This handover closes the **local
leg only**; the upstream-app leg is explicitly deferred (S6 below). Final
closure standard remains the board operator's.

## What shipped (local pass)

- **Normal visibility (already true, now pinned).** `/bitchat` is a normal
  surface: routed, Dashboard card outside `advancedSurfaceIds`,
  `bitchat_local` granted to Knight/Sorcerer/Wizard in
  `docs/UDOS_DOCUMENTATION.md`. No display-mode change carries any automatic
  beaconing, transmission or cloud submission (tested, below).
- **S0 Provenance split.** `docs/UDOS_DOCUMENTATION.md` §BitChat and
  `docs/UCORE_NETWORK_SPEC_2026.md` §3 now state uCore's `/bitchat` is its own
  SQLite + WebSocket surface, distinct from `permissionlesstech/bitchat`
  (BLE/Noise, optional Nostr) — no Depot record, no verified build, no
  interop. The spec's NaCl/AES-GCM encryption and mDNS over-claims are
  corrected: the code has neither; frames are plaintext over local WS/REST.
- **S1 No-auto-beacon contract.** `MeshDiscoveryService.start()` docstring +
  `test_start_creates_no_tasks_and_sends_nothing`; WS handshake/mount tests
  assert no `announce` fires. Only the button / `POST /announce` / WS
  `announce` frame beacons. No production beacon-path change.
- **S2 Profile + capability gate + sender identity.** All seven
  `bitchat_api` handlers and the WS upgrade gate via connections_api
  `profile()` (401 unauthenticated, no new token scheme) + K09
  `bitchat_local` (403 for guest residue). Sender name/peer are
  server-derived from the active profile + registry local peer; a
  client-claimed name is stored only as untrusted `claimed_sender_name`.
  Additive `profile_id` column (migration-safe; pre-K15 rows keep NULL and
  stay invisible to profile-scoped reads). Tests: unauth → 401, guest → 403,
  spoofed sender ignored, profile B cannot read or capture profile A's
  messages.
- **S3 Explicit mission intake.** `convert_message_to_task` +
  `POST /convert-to-task` accept an optional `mission`, validated exactly as
  `feed_api` does (belongs to the active profile **and**
  `mission.binder == binder`, else 400), then passed to
  `promote_activity_to_task(mission=...)`. Task body keeps
  msg_id/sender/peer/profile/timestamp. UI: optional Mission picker in the
  Convert modal (explicit only; "No mission" = unchanged behaviour). Note:
  `feed_workflow.promote_activity_to_task` requires an int activity id, so
  the mock activity keeps `int(time.time())` and traceability lives in
  body/`external_id`; repeat conversions of the same message still dedupe
  via `content_key`.
- **S4 Binder evidence hardening.** Frontmatter now carries `msg_ids`,
  `sender_name`, `sender_peer_id`, `profile`, `source: bitchat`; values are
  quote/newline-sanitised. Repeat same-day/same-title saves get a
  content-hash suffix (then a counter) — never a silent overwrite.
- **S5 Delivery/offline/trust/privacy ceiling.** Copy now says "Connected
  (this server)" / "Messages stay on this server" (no "Live mesh"). Tests:
  two WS clients on one server exchange; disconnect loses nothing stored and
  queues nothing; `parse_beacon_payload` confers no trust (K14 sanitisation
  stands). No transport code added: no BLE/LoRa/relay, no E2E encryption, no
  offline outbox — WS peers are browser clients of one host.

## S6 — Upstream/Depot leg (deferred, checklist only, no code)

Gated on `6d717` (Depot) + `b1ecd` (Phase 4); owners: those cards' owners
(board operator to confirm). Nothing here redistributes a binary.

1. Provenance: official release/tag, licence, supported platform,
   App Store listing or a verified build recorded under Depot.
2. Qualified host adapter (uCoreMac or equivalent) for an explicit,
   user-selected app launch — never an automatic launch.
3. Synthetic-data handoff proof first (user-selected import), keeping uCore
   profile isolation and explicit Binder/uFlow promotion.
4. Real interoperability only with two opted-in devices and separate
   evidence; review source identity, delivery status, retention, feed
   copies and the shared WS/store authorization boundary.
5. No automatic relay fallback, account access, beaconing or history import.

## Verification (this round)

```
cd backend && .venv/bin/python -m pytest tests/test_bitchat_store.py tests/test_mesh_transport.py tests/test_mission_objectives.py tests/test_human_roles_matrix.py -q
cd frontend-vue && npm run type-check && npm run test   # vitest incl. BitChatSurface.test.ts
python3 scripts/check_home_path_policy.py && git diff --check
```

Operator decisions adopted as recommended defaults (Q1–Q7): close the local
leg with the upstream leg deferred/gated; mirror the feed_api
mission↔binder rule; profile name authoritative (claimed alias untrusted
only); additive `profile_id` column; honest "Connected (this server)" copy;
`6d717`/`b1ecd` own the upstream record (no new card invented); reuse
`profile()` semantics for WS auth (no new token scheme). Guest handling
follows the curation_api D4 precedent (authenticated non-guest), recorded
here because the raw K09 guest row lists `bitchat_local: True` for reads.
