# User guides

Owner: Product owners. Updated 2026-12-04.

These are the canonical task guides. Each one answers "how do I do this in uDos" and points at
the specification that owns the contract, rather than restating it. Specs stay in [`docs/`](../);
historical pages are kept for provenance and are listed in the redirect table below.

## Task guides

| Guide | Use it when |
| --- | --- |
| [Start a mission and keep a Binder](MISSIONS_AND_BINDERS.md) | You have an objective and need it tracked, with the resulting material collected |
| [Find knowledge and manage overlays](KNOWLEDGE_AND_OVERLAYS.md) | You are reading installed knowledge, or keeping personal and shared notes separate |
| [Connect an account and sync](CONNECT_ACCOUNTS_AND_SYNC.md) | You want Google or Apple records available locally |
| [Exchange files on Linux](FILES_ON_LINUX.md) | You are importing or exporting bookmarks, or configuring a mail client |
| [Prepare and publish an edition](EDITIONS_AND_PUBLISHING.md) | You are assembling material for release, locally or through a provider |

## Environment guides

| Guide | Use it when |
| --- | --- |
| [First-time setup and quickstart](QUICKSTART.md) | The installation is running and you are configuring it for the first time |
| [Google OAuth app setup](GOOGLE_OAUTH_SETUP.md) | You are creating the Google credentials a connection needs |
| [Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md) | You are rebuilding or repairing the backend environment |
| [Install Snackbar on macOS](SNACKBAR_MACOS.md) | You want the Popcorn menu, clipboard and Safari dock app |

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
