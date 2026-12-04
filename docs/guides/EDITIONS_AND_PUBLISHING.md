# Prepare and publish an edition

An edition is a versioned artifact compiled from material you own. Preparing one is local work;
releasing it to a destination is a separate, explicit step with its own permissions.

## Prepare

1. Gather the selected material into a Binder. Do not assemble an edition from loose files.
2. Export locally and review the audience, provenance and permissions before releasing anything.
3. Preview the unresolved and restricted links the build reports. A broken reference is a
   decision point, not a warning to ignore.
4. Check the licenses and privacy of everything included. Publishing public discovery metadata
   is separate from encrypting a payload.

## Release

1. Choose the destination. Local release is available to every role; cloud release needs an
   authorized destination and a qualified provider adapter.
2. Preview the account and destination before releasing.
3. Release, then read the result. A release that cannot complete must report failure; there is no
   silent fallback to another transport.
4. Optionally advertise a Beacon. A Beacon announces that a resource exists; it never grants
   trust or permission.

## What is not publishing

Local export and preparation are not cloud deployment. The retired docs-publish endpoints and
generic Git/shell execution endpoints stay retired. Role-aware cloud publishing requires the
adapter, the preview, backend permission checks and an auditable result — all four.

## Where the contract lives

- Edition compiler and publisher implementation: `uCorePub` (extension `ucore-publish`).
- Spatial destinations and URL mapping: [uDos documentation](../UDOS_DOCUMENTATION.md).
- Who owns which document: [Documentation ownership](../DOCUMENTATION_OWNERSHIP.md).
