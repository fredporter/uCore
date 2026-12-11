# K09 — Enforce roles and migrate identity (card `a46e5`)

Bounded first pass shipped 2026-12-11 on `main`. One authoritative
Wizard/Sorcerer/Knight capability matrix, an explicit migratable
crosswalk with preview/rollback, server-side enforcement pinned by
bypass tests, Wizard-only grant/revoke + owner recovery, and
role-gated Advanced/Wizard navigation — all on the existing two
stores (`identity.json`, `users.json`). No new account database, no
remote WordPress sync.

## Crosswalk (decision D1)

| Stored string | Canonical | Notes |
| --- | --- | --- |
| `wizard` | `wizard` | canonical |
| `owner` | `wizard` | bootstrap-only alias; first-boot seed |
| `administrator`, `admin` | `wizard` | WordPress boundary; never auto-granted remotely |
| `sorcerer` | `sorcerer` | canonical |
| `sorceror` | `sorcerer` | migration alias only |
| `editor` | `sorcerer` | D1 |
| `knight` | `knight` | canonical |
| `author`, `contributor`, `subscriber`, `user`, `guest`, `developer` | `knight` | D1 |
| `crypt`, `drone`, `tomb`, `ghost`, `beacon`, unknown | `knight` + needs-attention | D5; never a grant |

Migration: `GET /api/identity/migration/preview` (zero-write),
Wizard-only `POST /api/identity/migration/apply` + `/rollback`.
Apply canonicalises local profiles in place and records
`human_role`/`human_roles` on WordPress-store users (the WP `role`
string itself is kept as boundary data). Receipt:
`identity-migration-receipt.json` beside `identity.json` with
byte-exact backups; rollback restores both files byte-identically.
No silent rewrites on boot — loads resolve through the alias table.

## Enforcement

`backend/app/services/human_roles.py` is the single predicate source.
Consolidated onto it: `publishing_capabilities()`, direct Google
(`direct_google` / admin=`grant_revoke`), assistant capabilities,
edition/canon/catalogue/skills gates (via `has_publishing_capability`),
execution scope, Popcorn menu, schedule/maintenance admin, device-name
change. Profile switching requires an existing profile (no auto-create
elevation); unauthenticated switching is refused. `map-inbound` stays
mapping-only (D4): response carries `suggested_human_role` as data with
`grants_local_role: false`, persists nothing. `X-Udos-Role` header
spoofing is ignored; synthesised guests resolve to no capabilities.

Grant/revoke (S3): `POST /api/identity/profile` role changes and
`PATCH /api/identity/users/{id}` role changes require the active local
Wizard; transitions are audited into store `meta.role_audit`.
Demoting the last Wizard is refused. Owner recovery re-asserts Wizard
only when the salvaged file's `install_id` matches (D3); otherwise no
promotion occurs. First boot seeds `wizard` only when no identity file
exists; later profiles default `knight` (D2). The `developer` string
keeps its historical execution-scope alias in
`execution_authority` only — it canonicalises to `knight` everywhere
auditable.

Frontend (S4): selector is `{Wizard, Sorcerer, Knight}`; `GET
/api/identity/me` exposes `human_roles`; the System `pages` (Wizard
workspace) tab and Secret Store section are capability-gated, the role
select disables without `grant_revoke`; `advancedView` remains display
preference only (a Knight toggling Advanced gains no tab, a Wizard in
calm view loses none).

## Evidence

- `backend/tests/test_human_roles_matrix.py` — every
  `UDOS_DOCUMENTATION.md` matrix row pinned against the predicate;
  full crosswalk table; unknown strings never grant.
- `backend/tests/test_identity_migration.py` — preview zero-write
  (bytes unchanged); apply canonicalises + receipt + idempotent;
  rollback byte-identical for both stores.
- `backend/tests/test_role_enforcement.py` — Knight denied role
  change/migration/Google/admin caps with no side effects; Sorcerer
  denied admin caps; Wizard grant→sorcerer / revoke→knight effective
  and audited; last-Wizard demotion refused; recovery `install_id`
  mismatch refused; header spoofing cannot elevate; WP inbound grants
  nothing.
- `frontend-vue/src/stores/identity.test.ts` — selector renders
  `{Wizard, Sorcerer, Knight}` only; capabilities deny by default and
  map from `/api/identity/me`.
- `docs/UDOS_DOCUMENTATION.md` matrix flipped from target to enforced
  wording; backlog/sprint evidence amended (edges-only, Act-20 kept).

## Honest ceiling / deferred

Remote WordPress sync, OS-permission and provider-consent integration,
remote Drone enrollment/device principals (K14/K15), and in-app canon
editing remain open. `publish_cloud` is permission, not a delivery
claim — cloud adapters still need their own qualification. Legacy
`advancedView` persistence and stored Ghost profiles are retired from
the selector but not purged (Ghost previews to `knight` + receipt).
Host-trusted local profile switching is retained; no remote enrollment
is claimed. Followers K10/K11/K14/K13 recorded their "pending K09"
gates as satisfied-by-code by this pass; their closure remains their
own operators' calls.
