# User guides

Owner: Product owners. Updated 2026-12-04.

These are the canonical task guides. Each one answers "how do I do this in uDos" and points at
the specification that owns the contract, rather than restating it. Specs stay in [`docs/`](../);
historical pages are kept for provenance and are listed in the redirect table below.

There are three audiences in this folder. **Beginner task guides** are for
everyday use. **Installation & recovery** guides get a Mac from nothing to a
running uCore, and back from breakage. **Maintainer & installation-administrator**
guides are for the person who owns the machine installation itself; they stay
in this folder for discoverability but are separate from beginner learning and
are labelled as such.

## Beginner task guides

| Guide | Use it when |
| --- | --- |
| [First-time setup and quickstart](QUICKSTART.md) | The installation is running and you are configuring it for the first time |
| [Start a mission and keep a Binder](MISSIONS_AND_BINDERS.md) | You have an objective and need it tracked, with the resulting material collected |
| [Find knowledge and manage overlays](KNOWLEDGE_AND_OVERLAYS.md) | You are reading installed knowledge, or keeping personal and shared notes separate |
| [Connect an account and sync](CONNECT_ACCOUNTS_AND_SYNC.md) | You want Google or Apple records available locally |
| [Exchange files on Linux](FILES_ON_LINUX.md) | You are importing or exporting bookmarks, or configuring a mail client |
| [Prepare and publish an edition](EDITIONS_AND_PUBLISHING.md) | You are assembling material for release, locally or through a provider |

## Installation & recovery

| Guide | Use it when |
| --- | --- |
| [Install uCore on macOS](INSTALL_MACOS.md) | You are installing uCore on a Mac for the first time |
| [Offline models, apps and skills](OFFLINE_MODELS_APPS_AND_SKILLS.md) | You want local AI, or a straight answer about apps and skills |
| [Recovery](RECOVERY.md) | Something that was running is now broken |
| [Install Snackbar on macOS](SNACKBAR_MACOS.md) | You want the Popcorn menu, clipboard and Safari dock app |

## Maintainer & installation-administrator (external)

| Guide | Use it when |
| --- | --- |
| [Google OAuth app setup](GOOGLE_OAUTH_SETUP.md) | You are the installation administrator creating the Google credentials a connection needs |
| [Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md) | You are rebuilding or repairing the backend Python environment (maintainer) |

## Superseded pages and their redirects

A superseded page keeps its content for provenance and carries a `superseded-by` banner. The
banner and this table are checked against each other by
`scripts/check_documentation_guides.py`; a page cannot be redirected by name alone. Read the
canonical guide instead of the source.

| Superseded source | Canonical guide | Recorded |
| --- | --- | --- |
| [Vault, Binder, Workflow and AssistUI integration](../VAULT_BINDER_WORKFLOW_INTEGRATION.md) | [Start a mission and keep a Binder](MISSIONS_AND_BINDERS.md) | 2026-12-04 |
| [uKnowledge offline library architecture](../UKNOWLEDGE_OFFLINE_LIBRARY_ARCHITECTURE.md) | [Find knowledge and manage overlays](KNOWLEDGE_AND_OVERLAYS.md) | 2026-12-04 |
| [Knowledge and reading alignment](../plans/KNOWLEDGE_READER_ALIGNMENT_2026-11-09.md) | [Find knowledge and manage overlays](KNOWLEDGE_AND_OVERLAYS.md) | 2026-12-04 |
