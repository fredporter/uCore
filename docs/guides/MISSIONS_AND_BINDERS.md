# Start a mission and keep a Binder

A **Mission** is the objective. A **Binder** is the collection that results from working on it.
Tasks belong to uFlow and are the things you actually do. Keep those three apart and the work
stays findable.

## Start

1. Open Workflow → Mission Control and write the objective in one sentence. "Ship the November
   release notes" is a mission; "write" is not.
2. Let uFlow create the tasks, or add them yourself. Tasks are the only scheduled unit.
3. Choose or create the Binder that will hold briefs, drafts and research gathered for it.
4. Select the Binder in the shared sidebar to rename it. Renaming moves the label, not the files.

## Work

- Use **Tasks** to track what is in progress and **Queue** to inspect background results. A
  result that never returns stays visible as a failure; nothing is silently retried into a
  different history.
- Save material into the Binder as you go. A message can be promoted into the Binder or into a
  task, but it never does either on its own.
- Keep the objective stable. If the mission changes, record the change rather than quietly
  editing the old text, so the Binder's contents still make sense later.

## Routes

The assistant surfaces moved: `/assistui/*` still resolves through the router, but it redirects
(to the dashboard, or to a Snackbar tab depending on the requested tab). Link to the dashboard
and the Snackbar routes instead of the old assistant paths.

## Where the contract lives

- Workflow, task and mission ownership: uFlow. uCore hosts the surfaces.
- Route and tab ownership: [Surface ownership](../SURFACE_OWNERSHIP.md).
- Historical walkthrough, retained for provenance:
  [Vault, Binder, Workflow and AssistUI integration](../VAULT_BINDER_WORKFLOW_INTEGRATION.md).
