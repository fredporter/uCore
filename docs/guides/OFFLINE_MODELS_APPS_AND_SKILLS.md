# Offline models, apps and skills

Audience: a beginner who wants local AI without a cloud account, and honest
answers about what uCore installs, what the host provides, and what is refused.
Status words are defined in [First-time setup and quickstart](QUICKSTART.md).

There are three different things on this page, and they behave differently:

| Thing | Who owns the bytes | Status |
| --- | --- | --- |
| Ollama and its models | The host — Ollama installed on your machine | **Installed / provided by host** |
| Applications (in the catalogue) | uCore stages a verified copy under `UDOS_HOME/apps/<id>` | **Installed** as a catalogue (53 entries); execution **Supported** for reviewed apps that declare it (A02, Docker) |
| Skills (43 in the catalogue) | Host-provided builtin skills | **Installed / provided by host**, enable/disable gated |

## Local models: Ollama is host-provided

- **Installed (host-provided).** Ollama is a host tool. uCore reports it and
  **never installs a second copy beside the host's**: asking the catalogue to
  install Ollama is refused (HTTP 409) with “provided by the host; installing a
  second copy beside 'ollama' is not offered”. Model bytes always stay
  Ollama-owned; the app installer will not stage them.
- **Live inventory.** What you can actually use is whatever Ollama currently
  reports. uCore reads one live inventory (installed tags, running models,
  usage, disk policy) — there is no separate uCore-side list to trust instead.
  If Ollama is not running, the inventory reports it offline rather than
  inventing models.
- **Continue without AI.** At first setup you may choose an installed model or
  continue without AI. Choosing none is a complete, supported way to use
  uCore locally; nothing else breaks.
- **Downloading another model is an explicit, durable job — Manual to start.**
  Pulling a named model tag happens through the durable model-download job
  (`POST /api/assistant/models/pull`), not through the app catalogue. The job
  record is durable and survives a restart (non-terminal jobs return to the
  queue and are retried, up to 3 attempts); partial model bytes are resumed
  server-side by Ollama. So the honest unit of durability is the **job
  record plus Ollama's own resume**, not a uCore copy of the bytes. Jobs appear
  in the unified Queue as `model-download` work with percentage progress. A
  minimum free-disk floor can refuse a pull before it starts.
- **Reviewed model packs: currently none.** The reviewed-pack library is
  empty (`[]`) until a Wizard seeds reviewed packs into the catalogue. Until
  then there is no “recommended pack” to download from uCore — only models
  Ollama already has, or a tag you explicitly pull yourself.

## Applications: a reviewed catalogue, most of it not installable

The catalogue (`config/app-catalogue.json`, checked by
`scripts/check_app_catalogue.py`) holds **53 entries**: 1 reviewed
application (Ollama, host-provided as above), **9 `discovered-unqualified`
applications** (uCode Studio, uCore Publish, HomeNook, uCode+ Studio,
Groovebox, Sonic Screwdriver, uCoreGoo Bridge, SnackMachine, uCode2), and 43 reviewed
skills (below).

- **Discovered-unqualified means never installable.** Those 9 entries exist so
  their owner is visible. They have no reviewed licence/version/signature and
  the installer refuses them before writing a byte. Any guide, badge or memory
  that says they can be installed from here is wrong until a catalogue review
  promotes an entry — none has been promoted by the K07/K08 passes.
- **What an install means, where it is offered:** stage under
  `UDOS_HOME/apps/staging/<id>`, hash-verify the bytes, then atomically switch
  `UDOS_HOME/apps/<id>/active.json`, retaining the previous version for
  rollback. A failed attempt never touches the active pointer. **Verify**
  re-hashes the active payload; **rollback** restores the recorded previous
  version. Mutating catalogue actions require the `manage_applications`
  capability (administrator profile); reads do not.
- **Execution is Supported for reviewed apps that declare it (A02).** A reviewed
  application whose catalogue entry carries an `execution` block (a pinned
  container image) can be **Run** from the Snackbar Applications panel: uCore
  stages copies of the input files you name (they must live in your Vault,
  Shared folder, or run staging), runs the app in an isolated container with
  no network (unless the entry allows loopback), CPU/memory/time/output
  limits, and audited credentials, then shows the bounded log and the output
  list. Runs need Docker running; without it, runs are refused with a clear
  message and nothing else in uCore is affected. Installing alone does not
  make an app runnable — only a reviewed entry with an execution contract
  gets a Run button. No reviewed app declares one yet, so today there is
  nothing to run until a Wizard reviews and adds one (A03 brings the first).
- **Removal is Unavailable (A03).** `DELETE /api/catalogue/{id}` answers
  **501** (`not-implemented`) with the reason: data-preserving removal is a
  later card; the payload, active pointer and retained previous version are
  left exactly as they are. Do not delete `UDOS_HOME/apps/<id>` by hand to
  simulate an uninstall — nothing here promises that is safe.

## Skills: host-provided, enable/disable gated

- **Installed (host-provided).** The 43 catalogue skills are builtin skills
  published through the skills registry, with version and provenance shown in
  Settings. They are not staged by the app installer, and externally packaged
  Python/shell skill bundles stay refused — the A02 executor runs reviewed
  applications only, never skill bundles.
- **Enable/disable is the organise control.** Each skill can be enabled or
  disabled; the choice persists in `$UDOS_HOME/skill-state.json` (default:
  enabled). Disabling a skill removes it from what runs; it does not delete
  the skill or its outputs.
- **Draft outputs are labelled honestly.** A skill whose output kind is
  `draft` is shown as “Draft only (validation: not-run)” (uCode drafts) —
  produced, but not validated. Treat a draft as a starting point to review,
  never as finished work.
- **Proposed:** the reading-pack demonstration and data-preserving uninstall
  wait on A03 (`40b08`) — outputs stay in the run folder until then, and
  `DELETE` keeps its 501. Externally packaged skill bundles stay refused even
  though reviewed applications can run (A02).
