# Vault seed template notes

Use ordinary Notepad Markdown to plan additions to the public Vault templates.
Keep a private idea in the Personal Vault, a team proposal in its Shared vault,
and an approved public proposal beside the maintained templates in the product
repository. Each note follows the Git history and access rules of its own vault
or repository.

| Template | Current baseline | Areas to explore |
| --- | --- | --- |
| [Personal Vault](../../plates/vault/user_vault_seed.yaml) | Sandbox and Memory starter guidance. | A small example showing how a note becomes a Binder, how to cite a source from a research note, and how to revisit an earlier Git revision. Consider optional examples for a first Notepad entry, a decision log, and a research plan. |
| [Shared workspace](../../plates/vault/shared_workspace_seed.yaml) | Workspace structure for collaboration, intake, and tasks. | A short README explaining member access and responsibilities. Consider optional examples for a shared research brief, Binder handoff, source review, and a decision that needs workspace approval. |

Include enough starter material to help someone complete the first task. Put
longer examples behind an explicit import choice so each new Vault stays small.
Use synthetic content for examples. A template update should list the specific
paths it adds and how existing instances handle them.

## Reusable Notepad outline

Copy this outline into a new Markdown note when proposing a template change.

```markdown
# [Template name] improvement proposal

## Goal

Who is this for, and what should they be able to do?

## Proposed contents

| Path | Purpose | Starter or optional | Acceptance check |
| --- | --- | --- | --- |
| | | | |

## Areas to enhance

- What is missing or difficult in the current template?
- Which existing files or links would the proposal affect?

## Sources

- [Template and version](link-to-template-or-pinned-revision)
- [Supporting example or decision](link-to-authorised-source)

## Decision and validation

- Decision, reviewer, and link to the accepted change.
- First-run result and repair result from a disposable Vault.
```

Research, Enhance, and writing tools can propose edits using the
[document history and provenance contract](USER_VAULT_LAYOUT.md#document-history-and-provenance).
Link the proposal to the base template revision and cite evidence beside the
changes it supports. Before promoting a proposal for public review, check
that each excerpt and link is approved for the public audience.

After review, update the relevant seed plate and its version when the
installable contents change. Verify a fresh install and an additive repair
against a disposable Vault with an edited starter file. Keep planning notes
beside the authored template. The seed installs the files explicitly listed
in its plate.

## Seed package manifest, installer and receipt (K11, 2026-12-11)

The Personal Vault seed (`plates/vault/user_vault_seed.yaml`, v3.1.0) is a
distribution-ready package (`ucore-seed-vault/1`), not just a plate:

- The plate carries a top-level `seed_package:` block (schema, `seed_id`,
  `licence: CC0-1.0`, provenance `{source: builtin, upstream: uCore}`) beside
  `plate:` — the plate renderer never sees it.
- `plates/vault/user_vault_seed.manifest.json` pins every file's SHA-256 and
  size plus a digest over `{schema, seed_id, version, licence, files}`.
  Regenerate with `python3 scripts/check_seed_vault.py --write`; verify with
  `python3 scripts/check_seed_vault.py`. The builder
  (`backend/app/services/seed_vault.py`) stages the files and runs them
  through the K10 curation pipeline as shared items: the build is refused
  unless every file classifies `seed`, validates `ok`, and is not a
  duplicate — so a credential/home-path leak or an unlicensed file fails
  the gate by name. Installed files carry licence frontmatter; the staged
  bytes are the installed bytes.
- Install is preview/apply (`POST /api/user/workflow/seed`, authenticated
  non-guest; `{"preview": true}` writes nothing) or
  `scripts/user_vault_recovery.py repair`. Per file: `create` (absent),
  `unchanged` (identical), `upgrade` (differs from the seed but still equals
  the receipt — never edited by the user), `conflict` (user edit — never
  overwritten), `foreign` (case-variant/symlink/non-file in the way).
  Ownership is recorded atomically in `$UDOS_HOME/data/seed_install.json`
  keyed by the resolved vault path; a missing or tampered receipt fails
  safe (differing files become conflicts). Downgrades are refused.
- The seed endpoint installs vault docs only. The four technical Sandbox
  tasks and the Daily Review workflow are seeded by reset only behind
  explicit `{"seed_tasks": true}` (and by `flow_prune.py --reset-seed`);
  `_seed_user_tasks` is demo/maintainer-only and existence-guarded.
- Closure note: this bounded pass does not close K11 (`fb070`); closure
  waits on `8707b` K10 closing, which waits on `a46e5` K09. See
  `docs/handovers/K11_SEED_USER_VAULT_2026-12-11.md`.

## Scheduled workflow seed demo

From the uCore checkout, run the optional demo with local Ollama and the
installed `mistral:7b` model.

```sh
PYTHONPATH=backend .venv/bin/python scripts/demo_seed_workflow.py --provider ollama
```

Use `--model` to select another installed local Ollama model. On Mac, build
the uCoreMac Apple summary helper and point `UCORE_APPLE_SUMMARY_HELPER` at
its absolute path. Then run the same demo with `--provider apple_on_device`.

The demo creates a disposable owner profile, installs the Personal Vault
seed, and seeds the four Sandbox tasks and the manual Daily Review workflow.
It then creates a synthetic research Binder and runs three delay
occurrences through the background scheduler. The first returns a proposal
with the Friday decision and its exact citation. The second records the
unchanged revision. The third follows the newly accepted Monday edition.
The command prints the receipts and removes the disposable state on exit.
The live profile, Vault, and schedule registrations remain separate.

Add `--keep` to retain the demo in its temporary directory after the command
exits. Open `results.json` for the Sandbox board's lanes and task paths,
the Binder edition manifests, and the three workflow receipts. Paths inside
the report are relative to the displayed demo directory. The retained
`Vault/` and `runtime/` are disposable and can be removed after inspection.
