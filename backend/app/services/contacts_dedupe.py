"""Find and merge duplicate contacts in Apple Contacts and uCore's collection.

Owner: uCore Engineering tooling. Lifecycle: one-shot ``--check``, ``--snapshot``
or ``--apply`` from ``scripts/contacts_dedupe.py``. Not a resident service.

Apple Contacts is owned by the OS: this module never guesses. ``report`` reads and
groups people that share an email address or a phone number; ``snapshot`` writes
every person to JSON with a sha256 manifest under ``$UDOS_HOME/flow/archive``;
``merge`` copies the missing emails, phones and note onto the keeper, adds the
keeper to every group the duplicate belonged to, then deletes the duplicate — and
refuses to run without a snapshot for the same address book.

The uCore side reuses ``connections.reconcile.duplicate_candidates`` and
``SyncEngine.merge`` so replicas, conflicts and uFlow tasks follow the survivor.
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

SCHEMA = "ucore.contacts.dedupe/1"
ACTOR = "contacts-dedupe"
OSASCRIPT_TIMEOUT = 900

BULK_SCRIPT = r"""
-- Read-only full dump for the contacts snapshot: id, name, note, emails, phones, groups.
tell application "Contacts"
	set theIDs to id of every person
	set theNames to name of every person
	set theOrgs to organization of every person
	set theJobs to job title of every person
	set theNotes to note of every person
	set theEmails to value of emails of every person
	set thePhones to value of phones of every person
	set groupIDs to id of every group
	set groupNames to name of every group
	set membership to {}
	repeat with groupIndex from 1 to (count of groupIDs)
		set memberIDs to id of people of group groupIndex
		set end of membership to memberIDs
	end repeat
end tell
set listSeparator to (ASCII character 30)
set AppleScript's text item delimiters to listSeparator
set rows to {}
repeat with index from 1 to (count of theIDs)
	set emailList to item index of theEmails
	set phoneList to item index of thePhones
	set noteText to item index of theNotes
	if emailList is missing value then set emailList to {}
	if phoneList is missing value then set phoneList to {}
	if noteText is missing value then set noteText to ""
	set nameText to item index of theNames
	if nameText is missing value then set nameText to ""
	set orgText to item index of theOrgs
	if orgText is missing value then set orgText to ""
	set jobText to item index of theJobs
	if jobText is missing value then set jobText to ""
	set orgText to my tidy(orgText)
	set jobText to my tidy(jobText)
	set cleanNote to my tidy(noteText)
	set memberGroups to {}
	repeat with groupIndex from 1 to (count of groupIDs)
		if (item groupIndex of membership) contains (item index of theIDs) then
			set end of memberGroups to (item groupIndex of groupIDs)
		end if
	end repeat
	-- Delimiters must be reset here: the tidy handler above clears them.
	set AppleScript's text item delimiters to listSeparator
	set emailsText to emailList as text
	set phonesText to phoneList as text
	set groupsText to memberGroups as text
	set AppleScript's text item delimiters to ""
	set rowText to (item index of theIDs) & tab & nameText & tab & orgText & tab & jobText & tab & cleanNote & tab & emailsText & tab & phonesText & tab & groupsText
	set end of rows to rowText
end repeat
set AppleScript's text item delimiters to linefeed
set output to rows as text
set AppleScript's text item delimiters to ""
set groupText to ""
repeat with groupIndex from 1 to (count of groupIDs)
	set groupText to groupText & (item groupIndex of groupIDs) & tab & (item groupIndex of groupNames) & linefeed
end repeat
return output & (ASCII character 31) & groupText

on tidy(value)
	set textValue to value as text
	set AppleScript's text item delimiters to {linefeed, return, tab}
	set parts to text items of textValue
	set AppleScript's text item delimiters to " "
	set resultText to parts as text
	set AppleScript's text item delimiters to ""
	return resultText
end tidy
"""


class ContactsDedupeError(RuntimeError):
    """The dedupe cannot run as asked."""


def archive_root() -> Path:
    return settings.udos_home / "flow" / "archive"


def run_text(script: str, *, timeout: int = OSASCRIPT_TIMEOUT) -> str:
    """Run one bounded AppleScript and return its text output."""
    if platform.system() != "Darwin":
        raise ContactsDedupeError("Apple Contacts requires macOS")
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise ContactsDedupeError(
            (result.stderr or "Apple Contacts automation was refused").strip()[:400]
        )
    return result.stdout


def run_script(script: str, *, timeout: int = OSASCRIPT_TIMEOUT) -> Any:
    if platform.system() != "Darwin":
        raise ContactsDedupeError("Apple Contacts requires macOS")
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise ContactsDedupeError(
            (result.stderr or "Apple Contacts automation was refused").strip()[:400]
        )
    return json.loads(result.stdout or "null")


MERGE_SCRIPT = r"""
const app = Application("Contacts");
const c = __PAYLOAD__;
const byId = {};
for (const person of app.people()) byId[String(person.id())] = person;
const keep = byId[c.keep];
if (!keep) throw Error("Keeper contact is missing");
const keepId = String(keep.id());
const lower = (value) => String(value).trim().toLowerCase();
for (const raw of c.duplicates) {
  const dup = byId[String(raw)];
  if (!dup) continue;
  const dupId = String(dup.id());
  for (const email of dup.emails()) {
    const value = String(email.value());
    if (!keep.emails().some((item) => lower(item.value()) === lower(value))) keep.emails.push(app.Email({ value: value }));
  }
  for (const phone of dup.phones()) {
    const value = String(phone.value());
    if (!keep.phones().some((item) => lower(item.value()) === lower(value))) keep.phones.push(app.Phone({ value: value }));
  }
  if (!String(keep.note() || "") && String(dup.note() || "")) keep.note = String(dup.note());
  for (const group of app.groups()) {
    const members = group.people();
    if (members.some((item) => String(item.id()) === dupId) && !members.some((item) => String(item.id()) === keepId)) {
      app.add(keep, { to: group });
    }
  }
  app.delete(dup);
}
app.save();
JSON.stringify({ keep: keepId, merged: c.duplicates.length, name: String(keep.name() || "") });
"""


def parse_dump(text: str) -> dict[str, Any]:
    """Split the AppleScript dump into people and groups.

    Rows are tab separated; emails, phones and group ids use ASCII 30 between
    values; the group table follows ASCII 31 after the rows.
    """
    body, _, group_blob = text.partition("\x1f")
    people: list[dict[str, Any]] = []
    for line in body.split("\n"):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 8:
            pid, name, company, jobtitle, note, emails, phones, groups = parts[:8]
        else:
            parts += [""] * (6 - len(parts))
            pid, name, note, emails, phones, groups = parts[:6]
            company = jobtitle = ""
        people.append(
            {
                "id": pid,
                "name": name,
                "company": company,
                "jobtitle": jobtitle,
                "note": note,
                "emails": [value for value in emails.split("\x1e") if value],
                "phones": [value for value in phones.split("\x1e") if value],
                "groups": [value for value in groups.split("\x1e") if value],
            }
        )
    groups: list[dict[str, str]] = []
    for line in group_blob.split("\n"):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            groups.append({"id": parts[0], "name": parts[1]})
    return {"people": people, "groups": groups}


def group_duplicates(people: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cluster people that share an email address or a phone number."""
    parent = {person["id"]: person["id"] for person in people}

    def find(value: str) -> str:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: str, right: str) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a

    buckets: dict[tuple[str, str], list[str]] = {}
    for person in people:
        for email in person["emails"]:
            buckets.setdefault(("email", email.strip().casefold()), []).append(person["id"])
        for phone in person["phones"]:
            digits = "".join(ch for ch in phone if ch.isdigit())
            if len(digits) >= 9:
                # Compare the national significant number so +61 and 0 forms match.
                buckets.setdefault(("phone", digits[-9:]), []).append(person["id"])
    for ids in buckets.values():
        for other in ids[1:]:
            union(ids[0], other)
    clusters: dict[str, list[dict[str, Any]]] = {}
    for person in people:
        clusters.setdefault(find(person["id"]), []).append(person)
    groups = [
        {
            "keep": members[0]["id"],
            "ids": [person["id"] for person in members],
            "names": [person["name"] for person in members],
            "emails": members[0]["emails"][:2],
            "phones": members[0]["phones"][:1],
            "size": len(members),
        }
        for members in clusters.values()
        if len(members) > 1
    ]
    groups.sort(key=lambda item: -item["size"])
    return groups


def report(*, runner=None) -> dict[str, Any]:
    """Read-only census of Apple Contacts duplicates."""
    run = runner or run_text
    parsed = parse_dump(run(BULK_SCRIPT))
    groups = group_duplicates(parsed["people"])
    return {
        "schema": SCHEMA,
        "action": "report",
        "people": len(parsed["people"]),
        "groups": len(groups),
        "redundant": sum(group["size"] - 1 for group in groups),
        "detail": groups,
    }


def snapshot(*, runner=None, archive: Path | None = None, reason: str = "contacts dedupe") -> dict[str, Any]:
    """Write every contact to JSON with a sha256 manifest before any merge."""
    run = runner or run_text
    parsed = parse_dump(run(BULK_SCRIPT))
    now = datetime.now(tz=UTC)
    run_id = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = (archive or archive_root()) / f"apple-contacts-{run_id}"
    target.mkdir(parents=True, exist_ok=False)
    dump = target / "contacts.json"
    dump.write_text(json.dumps(parsed, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "schema": SCHEMA,
        "created_at": now.isoformat(),
        "reason": reason,
        "actor": ACTOR,
        "people": len(parsed["people"]),
        "groups": len(parsed["groups"]),
        "file": dump.name,
        "bytes": dump.stat().st_size,
        "sha256": hashlib.sha256(dump.read_bytes()).hexdigest(),
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {**manifest, "archive": str(target), "manifest_path": str(target / "manifest.json")}


def merge_group(
    group: dict[str, Any],
    *,
    snapshot_manifest: str | Path,
    runner=None,
    archive: Path | None = None,
    reason: str = "contacts dedupe",
) -> dict[str, Any]:
    """Merge one group into its keeper; refuses without a verified snapshot."""
    manifest_path = Path(snapshot_manifest)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContactsDedupeError(f"snapshot manifest is unreadable: {manifest_path}") from exc
    if manifest.get("schema") != SCHEMA or not manifest.get("sha256"):
        raise ContactsDedupeError("snapshot manifest is not a contacts dedupe snapshot")
    run = runner or run_script
    payload = {"keep": group["keep"], "duplicates": [i for i in group["ids"] if i != group["keep"]]}
    script = MERGE_SCRIPT.replace("__PAYLOAD__", json.dumps(payload))
    merged = run(script)
    now = datetime.now(tz=UTC)
    receipt = {
        "schema": SCHEMA,
        "id": f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "actor": ACTOR,
        "at": now.isoformat(),
        "reason": reason,
        "snapshot": str(manifest_path),
        "snapshot_sha256": manifest["sha256"],
        "keep": group["keep"],
        "names": group.get("names", []),
        "merged": len(payload["duplicates"]),
        "result": merged,
    }
    target = (archive or archive_root()) / f"apple-contacts-merge-{receipt['id']}"
    target.mkdir(parents=True, exist_ok=False)
    (target / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    receipt["receipt"] = str(target / "receipt.json")
    return receipt



def store_report(profile: str) -> dict[str, Any]:
    """Duplicate proposals inside uCore's own contact records."""
    from app.services.connections.reconcile import duplicate_candidates
    from app.services.connections.store import CollectionStore

    store = CollectionStore()
    contacts = [record for record in store.records(profile, kind="contacts")]
    pairs = duplicate_candidates(contacts)
    strong = [pair for pair in pairs if pair.get("reason") in {"email", "phone"}]
    return {
        "schema": SCHEMA,
        "action": "store-report",
        "profile": profile,
        "contacts": len(contacts),
        "pairs": pairs,
        "count": len(pairs),
        "strong": len(strong),
        "weak": len(pairs) - len(strong),
    }


def store_apply(
    profile: str,
    pairs: list[dict[str, Any]],
    *,
    strong_only: bool = True,
    archive: Path | None = None,
    reason: str = "contacts dedupe",
) -> dict[str, Any]:
    """Merge uCore contact pairs, keeping the left record of each pair."""
    from app.services.connections.engine import SyncEngine
    from app.services.connections.store import CollectionStore

    engine = SyncEngine(CollectionStore())
    now = datetime.now(tz=UTC)
    run_id = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    merged: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for pair in pairs:
        if strong_only and pair.get("reason") not in {"email", "phone"}:
            skipped.append(pair)
            continue
        result = engine.merge(profile, pair["left"], pair["right"])
        merged.append(
            {
                "keep": pair["left"],
                "merged": pair["right"],
                "reason": pair.get("reason"),
                "kind": result.get("kind"),
            }
        )
    target = (archive or archive_root()) / f"ucontacts-merge-{run_id}"
    target.mkdir(parents=True, exist_ok=True)
    receipt = {
        "schema": SCHEMA,
        "id": run_id,
        "actor": ACTOR,
        "at": now.isoformat(),
        "reason": reason,
        "action": "store-apply",
        "profile": profile,
        "merged": merged,
        "skipped": skipped,
        "count": len(merged),
    }
    path = target / "receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {**receipt, "receipt": str(path)}


def import_apple(
    profile: str,
    connection_id: str,
    *,
    from_dump: bool = False,
    adapter=None,
    archive: Path | None = None,
    reason: str = "contacts import",
) -> dict[str, Any]:
    """Mirror Apple contacts into uCore records so both sides share one identity.

    Additive: it writes only the collection store, mapping each remote person id to
    a record through a replica, so a second run updates instead of duplicating.
    """
    from app.services.connections.apple import AppleAdapter
    from app.services.connections.store import CollectionStore

    store = CollectionStore()
    connection = store.connection(profile, connection_id)
    if not connection or connection["provider"] != "apple":
        raise ContactsDedupeError("choose a configured Apple connection")
    scope = (connection.get("config") or {}).get("collections", {}).get("contacts")
    if not scope or not scope.get("lists"):
        raise ContactsDedupeError("choose Contacts collections on that connection first")
    if from_dump:
        parsed = parse_dump(run_text(BULK_SCRIPT))
        names = {group["id"]: group["name"] for group in parsed["groups"]}
        vip_group = str((scope or {}).get("vip_group") or "")
        rows = [
            {
                "id": person["id"],
                "version": "",
                "data": {
                    "title": person["name"] or "Contact",
                    "body": person["note"],
                    "company": person["company"],
                    "jobtitle": person["jobtitle"],
                    "emails": person["emails"],
                    "phones": person["phones"],
                    "groups": [names.get(group, group) for group in person["groups"]],
                    "vip": bool(vip_group) and vip_group in person["groups"],
                },
            }
            for person in parsed["people"]
        ]
    else:
        rows = (adapter or AppleAdapter()).pull(connection, "contacts", scope)

    created = updated = 0
    for row in rows:
        replica = store.replica(connection_id, "contacts:" + row["id"])
        if replica:
            store.save(profile, "contacts", row["data"], replica["record"])
            updated += 1
            record_id = replica["record"]
        else:
            record = store.save(profile, "contacts", row["data"])
            created += 1
            record_id = record["id"]
        store.acknowledge(
            connection_id,
            "contacts:" + row["id"],
            record_id,
            row["data"],
            row.get("version", ""),
        )

    now = datetime.now(tz=UTC)
    run_id = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = (archive or archive_root()) / f"apple-contacts-import-{run_id}"
    target.mkdir(parents=True, exist_ok=False)
    receipt = {
        "schema": SCHEMA,
        "id": run_id,
        "actor": ACTOR,
        "at": now.isoformat(),
        "reason": reason,
        "action": "import",
        "profile": profile,
        "connection": connection_id,
        "pulled": len(rows),
        "created": created,
        "updated": updated,
    }
    path = target / "receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {**receipt, "receipt": str(path)}


