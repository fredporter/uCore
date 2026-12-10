"""Standards-based file handoff import for Linux stable-app exports (K04 subtask 5).

Owner: Snackbar coordination and the profile ``CollectionStore`` — the same owner as
the browser HTML and Thunderbird `.eml` imports. Import only: no export, no writeback,
no live adapter, no provider registration, no client database is ever opened.

Accepted subsets (everything else is rejected with an explicit error):

- vCard (``.vcf``): ``FN``/``N``, ``EMAIL``, ``TEL``, ``NOTE``, ``ORG``/``TITLE``,
  optionally ``UID``. Records become ``contacts``.
- iCalendar (``.ics``): ``VEVENT`` (``SUMMARY``/``DESCRIPTION``/``DTSTART``/``DTEND``/
  ``UID``) -> ``calendar``; ``VTODO`` (``SUMMARY``/``DESCRIPTION``/``DUE``/``STATUS``/
  ``UID``) -> ``tasks``. ``RRULE``/``RDATE``/``EXDATE`` and ``ATTACH`` are rejected:
  recurrence and attachments are outside this handoff.

Dedupe is by ``(kind, source_uid)`` within the profile, following the browser-library
pattern; re-importing the same file is idempotent (0 new). Writes go only through
``CollectionStore.save``. Bounded: the file must be at most 2 MB / 5000 components,
composing lines are unfolded per RFC 5545, and property values are size-capped.

The stable apps (Evolution, Thunderbird, GNOME Contacts/Calendar) keep managing their
own accounts; this handoff imports files they export. A qualified live adapter is a
named follow-on (AV-03/AV-04), not part of this card.
"""

from __future__ import annotations

import hashlib
import json
import re

MAX_BYTES = 2_000_000
MAX_COMPONENTS = 5000
MAX_VALUE = 100_000


def _unfold(text: str) -> list[str]:
    """Unfold RFC 5545 folded lines; reject NUL/control garbage upfront."""
    if "\x00" in text:
        raise ValueError("The file contains binary data")
    lines: list[str] = []
    for raw in re.split(r"\r\n|\n", text):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw.strip():
            lines.append(raw)
    return lines


def _split_prop(line: str) -> tuple[str, dict[str, str], str]:
    """Split NAME;PARAM=VALUE:value, honouring quoted parameter values."""
    head, sep, value = line.partition(":")
    if not sep:
        raise ValueError(f"Malformed property line: {line[:80]}")
    parts = re.split(r";(?!\")", head)
    name = parts[0].strip().upper()
    params: dict[str, str] = {}
    for part in parts[1:]:
        key, eq, val = part.partition("=")
        if eq:
            params[key.strip().upper()] = val.strip().strip('"')
    return name, params, value


def _unescape(value: str) -> str:
    return (
        value.replace("\\\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def _clean(value: str) -> str:
    value = _unescape(value).strip()
    if len(value) > MAX_VALUE:
        raise ValueError("A property value is too large")
    return value


def _components(lines: list[str]):
    """Yield (component-name, {name: [values]}) for BEGIN..END blocks."""
    stack: list[tuple[str, dict[str, list[str]]]] = []
    top: list[tuple[str, dict[str, list[str]]]] = []
    for line in lines:
        name, _params, value = _split_prop(line)
        if name == "BEGIN":
            stack.append((value.strip().upper(), {}))
        elif name == "END":
            if not stack:
                raise ValueError("END line without a matching BEGIN")
            comp, props = stack.pop()
            if value.strip().upper() != comp:
                raise ValueError(f"Mismatched BEGIN/END for {comp}")
            if stack:
                stack[-1][1].setdefault(comp, []).append(props)
            else:
                top.append((comp, props))
        elif stack:
            stack[-1][1].setdefault(name, []).append(_clean(value))
    if stack:
        raise ValueError("Unclosed component in file")
    return top


def _first(props: dict, *names: str) -> str:
    for name in names:
        values = props.get(name)
        if values:
            return values[0]
    return ""


def _repeated(props: dict, name: str) -> list[str]:
    return [v for v in (props.get(name) or []) if v]


def _reject_unsupported(props: dict, what: str) -> None:
    for prop in ("RRULE", "RDATE", "EXDATE", "ATTACH"):
        if prop in props:
            raise ValueError(
                f"{what} uses {prop}, which this file handoff does not import; "
                "export a single non-recurring item instead"
            )


def _dt(value: str) -> str:
    """Normalise DTSTART/DTEND/DUE to an ISO datetime (UTC) or date string."""
    value = value.strip()
    if not value:
        return ""
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:8]}"
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z)?", value)
    if m:
        y, mo, d, h, mi, s = m.groups()[:6]
        return f"{y}-{mo}-{d}T{h}:{mi}:{s}" + ("Z" if m.group(7) else "")
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2}))?)?(Z|[+-]\d{2}:?\d{2})?", value)
    if m:
        return value
    raise ValueError(f"Unsupported date value: {value[:40]}")


def _vcard_to_record(props: dict) -> dict:
    _reject_unsupported(props, "vCard")
    title = _first(props, "FN")
    if not title:
        given = _first(props, "N").split(";")
        parts = [p for p in ([given[1]] if len(given) > 1 else []) + ([given[0]] if given else []) if p]
        title = " ".join(parts) or _first(props, "EMAIL") or "Unnamed contact"
    org = _first(props, "ORG").split(";")[0]
    data: dict = {
        "title": title,
        "body": _first(props, "NOTE"),
        "emails": _repeated(props, "EMAIL"),
        "phones": _repeated(props, "TEL"),
        "company": org,
        "jobtitle": _first(props, "TITLE"),
        "source_uid": _first(props, "UID"),
        "source_app": "standard-handoff",
    }
    return {"kind": "contacts", "data": data}


def _vevent_to_record(props: dict) -> dict:
    _reject_unsupported(props, "Calendar event")
    start = _dt(_first(props, "DTSTART"))
    end = _dt(_first(props, "DTEND"))
    if not start:
        raise ValueError("Calendar event has no DTSTART; export it again with its start time")
    data: dict = {
        "title": _first(props, "SUMMARY") or "Event",
        "body": _first(props, "DESCRIPTION"),
        "start": {"dateTime": start},
        "end": {"dateTime": end or start},
        "source_uid": _first(props, "UID"),
        "source_app": "standard-handoff",
    }
    return {"kind": "calendar", "data": data}


def _vtodo_to_record(props: dict) -> dict:
    _reject_unsupported(props, "Task")
    status_raw = _first(props, "STATUS").upper()
    status = "completed" if status_raw in {"COMPLETED", "DONE"} else "todo"
    data: dict = {
        "title": _first(props, "SUMMARY") or "Task",
        "body": _first(props, "DESCRIPTION"),
        "status": status,
        "due": _dt(_first(props, "DUE")) or _dt(_first(props, "DTSTART")),
        "source_uid": _first(props, "UID"),
        "source_app": "standard-handoff",
    }
    return {"kind": "tasks", "data": data}


def parse_components(content: bytes, *, source: str = "auto") -> list[dict]:
    """Parse a .vcf/.ics export into ``{"kind", "data"}`` records (no store access)."""
    if not isinstance(content, (bytes, bytearray)):
        raise ValueError("Choose a .vcf or .ics file from your mail or calendar app")
    if len(content) > MAX_BYTES:
        raise ValueError("Choose a standards export under 2 MB")
    try:
        text = bytes(content).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("The file is not UTF-8 text; export it again as .vcf or .ics") from None
    lines = _unfold(text)
    if not lines:
        raise ValueError("The file is empty")
    top = _components(lines)
    if len(top) > MAX_COMPONENTS:
        raise ValueError(f"Choose an export with at most {MAX_COMPONENTS} items")
    records: list[dict] = []
    for comp, props in top:
        if comp == "VCARD":
            if source not in {"auto", "vcf"}:
                raise ValueError("That file is a contacts file, not a calendar file")
            records.append(_vcard_to_record(props))
        elif comp == "VCALENDAR":
            if source not in {"auto", "ics"}:
                raise ValueError("That file is a calendar export, not a contacts file")
            for sub in props.get("VEVENT", []):
                records.append(_vevent_to_record(sub))
            for sub in props.get("VTODO", []):
                records.append(_vtodo_to_record(sub))
        elif comp == "VEVENT":
            records.append(_vevent_to_record(props))
        elif comp == "VTODO":
            records.append(_vtodo_to_record(props))
        else:
            raise ValueError(f"Unsupported component {comp}; this handoff imports vCard and iCalendar items")
    if not records:
        raise ValueError("No contacts, events or tasks were found in that file")
    return records


def _record_id(profile: str, kind: str, source_uid: str) -> str:
    return hashlib.sha256(
        (profile + "\0" + kind + "\0" + source_uid).encode()
    ).hexdigest()[:32]


def import_standard(store, profile, content: bytes, *, source: str = "auto", filename: str = "") -> dict:
    """Import a .vcf/.ics export into the profile collection, idempotently.

    Dedupe key is ``(kind, source_uid)`` where ``source_uid`` is the component
    ``UID`` when present, else a hash of the canonical record content. An
    existing titled record keeps its local identity; a changed export updates
    it in place. Returns ``{"state", "imported", "updated", "matched", "mode",
    "kinds"}`` mirroring the browser handoff shape.
    """
    if source not in {"auto", "vcf", "ics"}:
        raise ValueError("Choose a contacts (.vcf) or calendar (.ics) export")
    records = parse_components(content, source=source)
    existing: dict[tuple[str, str], dict] = {}
    for row in store.records(profile):
        uid = row["data"].get("source_uid")
        if uid:
            existing[(row["kind"], uid)] = row
    imported = updated = 0
    kinds: dict[str, int] = {}
    seen_keys: set[tuple[str, str]] = set()
    for record in records:
        kind, data = record["kind"], dict(record["data"])
        uid = data.get("source_uid") or hashlib.sha256(
            json.dumps(data, sort_keys=True).encode()
        ).hexdigest()[:32]
        data["source_uid"] = uid
        kinds[kind] = kinds.get(kind, 0) + 1
        key = (kind, uid)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        current = existing.get(key)
        if current:
            merged = {**current["data"], **data}
            # Keep local-only fields the export does not carry.
            for keep in ("destinations", "flags", "local_list"):
                if keep in current["data"] and keep not in data:
                    merged[keep] = current["data"][keep]
            if merged != current["data"]:
                saved = store.save(profile, kind, merged, current["id"], current["revision"])
                updated += 1
            else:
                saved = current
        else:
            saved = store.save(profile, kind, data, _record_id(profile, kind, uid))
            imported += 1
        existing[key] = saved
    return {
        "state": "imported",
        "coordinator": "snackbar",
        "imported": imported,
        "updated": updated,
        "matched": len(records),
        "mode": "standard-file-handoff",
        "kinds": kinds,
    }
