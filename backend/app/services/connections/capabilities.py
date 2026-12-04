"""Declared connection capability inventory, recorded from the adapters.

Owner: uCore connections subsystem (N03 inventory).

Every fact below is transcribed from the adapter source, not inferred from a provider
name: ``providers.py`` (Google direct-cloud) and ``apple.py`` (local Mac apps) carry the
guards quoted here. ``provider_capabilities`` is the single contract the Connections API,
the sync engine and the Connections panel read, and both adapters take their writable
field maps from ``WRITABLE`` so the record cannot drift from what ``representation``
actually exports.

``docs/plans/WORKSPACE_CAPABILITY_AUDIT_2026-11-10.md`` carries ``render_matrix()``
between delimiters; ``scripts/check_connection_capability_matrix.py`` fails when the
rendered block and this module disagree.

No adapter is imported here, so the module stays free of import cycles.
"""

from __future__ import annotations

OPERATIONS = ("discover", "read", "create", "update", "delete")
WRITE_OPERATIONS = ("create", "update", "delete")
ALL_PLATFORMS = ("Darwin", "Linux", "Windows")

DISPLAY_NAMES = {"google": "Google", "apple": "Apple"}

PROVIDERS = {
    "google": {
        "mode": "direct-cloud",
        "adapter": "GoogleAdapter",
        "platforms": ALL_PLATFORMS,
        "account_identity": "oauth_profile_email_and_subject",
        "account_identity_detail": (
            "health.account records the profile email; the stored credentials keep the "
            "OpenID subject (sub) and it is re-checked at every token use"
        ),
        "readiness": "requires_connection_and_permissions",
        "requires": "connection_and_permissions",
    },
    "apple": {
        "mode": "local-apps",
        "adapter": "AppleAdapter",
        "platforms": ("Darwin",),
        "account_identity": "host_local_account_not_recorded",
        "account_identity_detail": (
            "the adapter is scoped to the apps on this Mac and stores no account identity"
        ),
        "readiness": "requires_connection_and_permissions",
        "requires": "macos_automation_permission",
    },
}

#: One entry per provider and collection. ``supported: False`` records a collection that
#: has no adapter path at all, which a write map alone could never express.
COLLECTIONS = {
    "google": {
        "tasks": {
            "supported": True,
            "native_identity": "TaskList.id + '/' + Task.id",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body", "status", "due"),
            "preconditions": (),
            "limitations": "Native field round-trip qualification pending.",
        },
        "contacts": {
            "supported": True,
            "native_identity": "People API resourceName (people/<id>)",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body", "emails", "phones", "starred"),
            "preconditions": (
                "A new contact joins the selected group; people/me means no group change.",
                "An update sends the remote etag and is rejected when the contact changed.",
            ),
            "limitations": "Starred is the Google starred contact group; native field round-trip qualification pending.",
        },
        "notes": {
            "supported": False,
            "native_identity": "none: no adapter path",
            "operations": {
                "discover": False,
                "read": False,
                "create": False,
                "update": False,
                "delete": False,
            },
            "writable_fields": (),
            "preconditions": (),
            "limitations": "No Drive notes adapter exists. Use Snackbar file handoff for Drive notes.",
        },
        "calendar": {
            "supported": True,
            "native_identity": "CalendarListEntry.id + '/' + Event.id",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body", "start", "end"),
            "preconditions": (
                "Start and end are required for create and update.",
                "An update sends the remote etag and is rejected when the event changed.",
            ),
            "limitations": "Native field round-trip qualification pending.",
        },
        "mail": {
            "supported": True,
            "native_identity": "Gmail message id (users/me/messages/<id>)",
            "operations": {
                "discover": True,
                "read": True,
                "create": False,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("read", "starred", "flags"),
            "preconditions": (
                "Update needs an existing linked message; a new message is never created.",
                "Colour flags map through labels configured for this connection.",
            ),
            "limitations": "Existing message flags and read state only: no sending and no copying. Read is capped at 200 messages per label.",
        },
    },
    "apple": {
        "tasks": {
            "supported": True,
            "native_identity": "Reminders list id + '/' + reminder id",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body", "status", "due"),
            "preconditions": (
                "A missing mapped reminder is reported, never recreated or deleted.",
            ),
            "limitations": "Native field round-trip qualification pending.",
        },
        "contacts": {
            "supported": True,
            "native_identity": "Contacts person id",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body", "emails", "phones"),
            "preconditions": (
                "A new contact needs an explicit Contacts group; 'all' is rejected.",
                "Existing addresses are preserved; only absent values are appended.",
            ),
            "limitations": "VIP membership is a scoped group outside the writable fields.",
        },
        "notes": {
            "supported": True,
            "native_identity": "Notes folder id + '/' + note id",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body"),
            "preconditions": (
                "Only plain notes can be updated; attachments or rich HTML are rejected.",
            ),
            "limitations": "Rich Apple Notes stay read-only here: edit the original to preserve formatting and attachments.",
        },
        "calendar": {
            "supported": True,
            "native_identity": "calendarIdentifier + '/' + event uid",
            "operations": {
                "discover": True,
                "read": True,
                "create": True,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("title", "body", "start", "end"),
            "preconditions": (
                "Start and end are required for create and update.",
                "An update is rejected when the event stamp changed.",
            ),
            "limitations": "Native field round-trip qualification pending.",
        },
        "mail": {
            "supported": True,
            "native_identity": "RFC Message-ID header of the message (not mailbox-unique)",
            "operations": {
                "discover": True,
                "read": True,
                "create": False,
                "update": True,
                "delete": False,
            },
            "writable_fields": ("read", "flags"),
            "preconditions": (
                "Update needs an existing linked message; a new message is never created.",
                "At most one colour flag; more than one is rejected before any write.",
            ),
            "limitations": (
                "Inbox only, first 200 messages. Existing messages only: no sending or "
                "copying. Message-ID is not guaranteed unique across mailboxes, so two "
                "messages can produce the same replica key."
            ),
        },
    },
}

#: The adapter write maps, derived from the declarations above and filtered to supported
#: collections, so ``representation`` exports exactly what is recorded here.
WRITABLE = {
    provider: {
        kind: frozenset(entry["writable_fields"])
        for kind, entry in collections.items()
        if entry["supported"]
    }
    for provider, collections in COLLECTIONS.items()
}

#: Account selection policy. Recorded because "the provider has an adapter" says nothing
#: about which account an operation touches.
ACCOUNT_SELECTION = {
    "policy": "explicit",
    "statement": (
        "No account is selected automatically. Browsing needs an explicit ?account= "
        "connection id and an unknown id is rejected; the combined view attaches the "
        "provider, account label and connection id to every record; push targets only the "
        "replicas of this connection or an explicit data.destinations entry; Google sign-in "
        "asks for prompt=select_account with one-use profile-bound state."
    ),
    "caveat": (
        "health.account is a display label, not a uniqueness constraint: two Google "
        "connections can record the same email address."
    ),
    "source": (
        "connections_api.py records(); engine.py SyncEngine._sync(); "
        "google_auth.py start()/finish()"
    ),
}


def provider_capabilities(provider: str, *, host_platform: str) -> dict:
    """Describe declared adapter code support, never credential or authorization readiness."""
    declared = PROVIDERS.get(provider)
    if declared is None:
        return {
            "adapter_available": False,
            "qualified": False,
            "readiness": "unsupported_provider",
            "mode": "",
            "platforms": [],
            "requires": "",
            "account_identity": "",
            "account_identity_detail": "",
            "collections": {},
        }
    available = host_platform in declared["platforms"]
    return {
        "adapter_available": available,
        "qualified": False,
        "readiness": declared["readiness"] if available else "unsupported_platform",
        "mode": declared["mode"],
        "platforms": list(declared["platforms"]),
        "requires": declared["requires"],
        "account_identity": declared["account_identity"],
        "account_identity_detail": declared["account_identity_detail"],
        "collections": {
            kind: _collection(entry, available=available)
            for kind, entry in COLLECTIONS[provider].items()
        },
    }


def _collection(entry: dict, *, available: bool) -> dict:
    reachable = available and entry["supported"]
    declared_write = any(entry["operations"].get(name) for name in WRITE_OPERATIONS)
    read_only = entry["supported"] and not declared_write
    if not entry["supported"]:
        state = "unsupported"
    elif not available:
        state = "unavailable"
    elif read_only:
        state = "read-only"
    else:
        state = "read-write"
    return {
        "supported": entry["supported"],
        "available": reachable,
        "state": state,
        "native_identity": entry["native_identity"],
        "read_only": read_only,
        "preconditions": list(entry["preconditions"]),
        **{name: bool(reachable and entry["operations"].get(name, False)) for name in OPERATIONS},
        "writable_fields": sorted(entry["writable_fields"]) if reachable else [],
        "limitations": entry["limitations"],
    }


def _cell(value) -> str:
    """Keep one table cell on one line with no stray column separators."""
    return str(value).replace("|", "/").replace("\n", " ").strip()


#: Platform columns the recorded document carries.
DOC_PLATFORMS = (("macOS", "Darwin"), ("Linux", "Linux"))


def render_matrix() -> str:
    """Render the recorded inventory as the markdown block the audit document carries."""
    lines = [
        "Recorded from `backend/app/services/connections/capabilities.py`. Do not edit by hand:",
        "`python3 scripts/check_connection_capability_matrix.py --check` fails when this block",
        "and the declared adapter contract disagree (`--write` regenerates it).",
        "",
        "| Provider | Mode | Adapter | Platforms | Requires | Account identity |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for provider, declared in PROVIDERS.items():
        lines.append(
            "| "
            + " | ".join(
                [
                    DISPLAY_NAMES[provider],
                    _cell(declared["mode"]),
                    _cell(declared["adapter"]),
                    _cell(", ".join(declared["platforms"])),
                    "`" + _cell(declared["requires"]) + "`",
                    "`"
                    + _cell(declared["account_identity"])
                    + "` — "
                    + _cell(declared["account_identity_detail"]),
                ]
            )
            + " |"
        )
    header = [
        "Provider",
        "Collection",
        "Native identity",
        "Discover",
        "Read",
        "Create",
        "Update",
        "Delete",
        "macOS",
        "Linux",
        "Writable fields",
        "Recorded limitation",
    ]
    lines += [
        "",
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * len(header)) + " |",
    ]
    for provider in PROVIDERS:
        per_platform = {
            label: provider_capabilities(provider, host_platform=value)["collections"]
            for label, value in DOC_PLATFORMS
        }
        for kind, entry in COLLECTIONS[provider].items():
            recorded = per_platform[DOC_PLATFORMS[0][0]][kind]
            row = [
                DISPLAY_NAMES[provider],
                kind,
                _cell(entry["native_identity"]),
                *["yes" if recorded[name] else "no" for name in OPERATIONS],
                *[per_platform[label][kind]["state"] for label, _ in DOC_PLATFORMS],
                _cell(", ".join(entry["writable_fields"]) or "none"),
                _cell(" ".join([*entry["preconditions"], entry["limitations"]])),
            ]
            lines.append("| " + " | ".join(row) + " |")
    lines += [
        "",
        "Account selection: `"
        + ACCOUNT_SELECTION["policy"]
        + "`. "
        + _cell(ACCOUNT_SELECTION["statement"]),
        "",
        "Caveat: " + _cell(ACCOUNT_SELECTION["caveat"]),
    ]
    return "\n".join(lines)

