"""Classify and collate mail into text-only records, without touching the mailbox.

Owner: uCore Engineering tooling, run by the Cronova pipeline and
``scripts/email_triage.py``. Nothing here deletes, moves or modifies a message:
it reads a message (or a folder of ``.eml`` files) and produces a collation record
with a stable UID, a class, a reporting period, a deterministic summary and a
redundancy verdict.

Classes cover what a working inbox actually carries: sales reports (daily, weekly,
monthly, part and whole), web statistics, notifications, invoices, confirmations,
noise and plain personal mail. ``redundant`` flags notifications for events that
have already passed or were cancelled/resolved, so removal can be proposed later —
by a human-approved batch, never by this module.

Records are text (JSONL) so the feed and spool can carry them; attachments are
named, hashed and referenced, never embedded.
"""
from __future__ import annotations

import email
import hashlib
import json
import re
from datetime import UTC, date, datetime
from email import policy
from email.message import Message
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "ucore.email.triage/1"
UID_PREFIX = "eml-"

CLASSES = (
    "invoice",
    "confirmation",
    "report",
    "stats",
    "notification",
    "noise",
    "personal",
)
EVIDENCE_HINTS = (
    "invoice", "tax invoice", "receipt", "statement", "contract", "purchase order",
    "remittance", "credit note",
)
REPORT_HINTS = ("report", "sales", "summary", "revenue", "takings", "performance")
STATS_HINTS = (
    "analytics", "statistics", "stats", "traffic", "visitors", "search console",
    "web performance", "site performance", "insights",
)
NOTIFICATION_HINTS = (
    "notification", "alert", "reminder", "notice", "status update", "scheduled",
    "maintenance", "outage", "confirm your", "verify your",
)
CONFIRMATION_HINTS = (
    "confirmation", "confirmed", "your order", "booking", "reservation",
    "itinerary", "ticket", "appointment",
)
NOISE_HINTS = ("unsubscribe", "newsletter", "promotion", "sale ends", "webinar", "digest")
REDUNDANT_HINTS = ("cancelled", "canceled", "resolved", "closed", "no action required",
                   "no longer", "completed", "passed")
PERIOD_WORDS = (
    ("daily", "daily"), ("day", "daily"),
    ("weekly", "weekly"), ("week", "weekly"),
    ("monthly", "monthly"), ("month", "monthly"),
    ("quarterly", "quarterly"), ("quarter", "quarterly"),
    ("annual", "annual"), ("yearly", "annual"), ("year to date", "annual"),
)
SCOPE_WORDS = (
    ("part", "part"), ("partial", "part"), ("to date", "part"), ("ytd", "part"),
    ("whole", "whole"), ("full", "whole"), ("complete", "whole"), ("summary", "whole"),
)
DATE_PATTERNS = (
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"),
    re.compile(r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|"
               r"September|October|November|December)\s+(\d{4})\b", re.IGNORECASE),
)
MONTHS = {
    name: index
    for index, name in enumerate(
        ["january", "february", "march", "april", "may", "june", "july", "august",
         "september", "october", "november", "december"], start=1)
}


def uid_for(message_id: str | None, fallback: str) -> str:
    """Stable, timestamp-friendly identifier: derived from Message-ID when present."""
    material = (message_id or fallback).strip().encode("utf-8", "replace")
    return UID_PREFIX + hashlib.sha256(material).hexdigest()[:12]


def _text_body(message: Message) -> str:
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and part.get_content_disposition() != "attachment":
                return part.get_content()
        return ""
    if message.get_content_type() == "text/plain":
        return message.get_content()
    return ""


def _attachment_names(message: Message) -> list[str]:
    names = []
    for part in message.walk():
        name = part.get_filename()
        if name:
            names.append(name)
    return names


def summarise(body: str, *, limit: int = 400) -> str:
    """Deterministic summary: the first meaningful lines plus any numeric highlights."""
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if not lines:
        return ""
    keep = [line for line in lines if not line.startswith(">")][:4]
    numbers = [
        line for line in lines
        if re.search(r"[$€£]\s?\d|\b\d+(?:\.\d+)?%|\b\d{2,}\b", line)
    ][:3]
    chosen = list(dict.fromkeys(keep + numbers))
    text = " · ".join(chosen)
    return text[:limit].strip()


def period_of(subject: str, body: str = "") -> tuple[str | None, str | None]:
    """Reporting period and scope (part or whole) from words in the subject."""
    haystack = f"{subject} {body[:400]}".casefold()
    period = next((value for word, value in PERIOD_WORDS if word in haystack), None)
    scope = next((value for word, value in SCOPE_WORDS if word in haystack), None)
    return period, scope


def classify(*, sender: str, subject: str, body: str = "", headers: dict[str, str] | None = None) -> tuple[str, float]:
    """Class and confidence. Header evidence outranks subject words."""
    headers = {key.casefold(): value for key, value in (headers or {}).items()}
    haystack = f"{subject} {body[:600]}".casefold()
    sender_l = (sender or "").casefold()

    if headers.get("list-unsubscribe") or headers.get("precedence", "").casefold() == "bulk":
        if any(word in haystack for word in EVIDENCE_HINTS):
            return "invoice", 0.9
        return "noise", 0.95
    if any(word in haystack for word in EVIDENCE_HINTS):
        return "invoice", 0.9 if "invoice" in haystack or "receipt" in haystack else 0.7
    if any(word in haystack for word in STATS_HINTS):
        return "stats", 0.8
    if any(word in haystack for word in REPORT_HINTS):
        return "report", 0.75
    if any(word in haystack for word in CONFIRMATION_HINTS):
        return "confirmation", 0.7
    if any(word in haystack for word in NOTIFICATION_HINTS):
        return "notification", 0.7
    if any(word in haystack for word in NOISE_HINTS):
        return "noise", 0.6
    if re.search(r"no-?reply|do-?not-?reply|notifications?@|bounce", sender_l):
        return "notification", 0.6
    return "personal", 0.5


def dates_in(text: str) -> list[date]:
    found: list[date] = []
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(text or ""):
            groups = match.groups()
            try:
                if len(groups) == 3 and groups[1].isdigit():
                    if len(groups[0]) == 4:
                        found.append(date(int(groups[0]), int(groups[1]), int(groups[2])))
                    else:
                        found.append(date(int(groups[2]), int(groups[1]), int(groups[0])))
                elif len(groups) == 3:
                    month = MONTHS.get(str(groups[1]).casefold())
                    if month:
                        found.append(date(int(groups[2]), month, int(groups[0])))
            except ValueError:
                continue
    return found


def redundancy(*, subject: str, body: str, klass: str, today: date | None = None) -> tuple[bool, str]:
    """A notification is redundant when its event has passed or it is closed out."""
    if klass not in {"notification", "confirmation"}:
        return False, ""
    now = today or datetime.now(tz=UTC).date()
    haystack = f"{subject} {body[:600]}".casefold()
    closed = next((word for word in REDUNDANT_HINTS if word in haystack), "")
    if closed:
        return True, f"marked {closed}"
    future = [value for value in dates_in(f"{subject}\n{body[:2000]}") if value >= now]
    if future:
        return False, ""
    past = dates_in(f"{subject}\n{body[:2000]}")
    if past:
        return True, f"event date passed ({max(past).isoformat()})"
    return False, ""



def triage_message(message: Message, *, raw_size: int = 0, today: date | None = None) -> dict[str, Any]:
    """One collation record: what it is, when it covers, what it said, keep or drop."""
    subject = str(message.get("Subject") or "").strip()
    sender = str(message.get("From") or "").strip()
    message_id = str(message.get("Message-ID") or "").strip() or None
    body = _text_body(message)
    headers = {key: str(value) for key, value in message.items()}
    klass, confidence = classify(sender=sender, subject=subject, body=body, headers=headers)
    period, scope = period_of(subject, body)
    redundant, reason = redundancy(subject=subject, body=body, klass=klass, today=today)
    attachments = _attachment_names(message)
    received = message.get("Date")
    return {
        "schema": SCHEMA,
        "uid": uid_for(message_id, f"{sender}|{subject}|{received}"),
        "class": klass,
        "confidence": round(confidence, 2),
        "period": period,
        "scope": scope,
        "redundant": redundant,
        "redundant_reason": reason,
        "summary": summarise(body),
        "sender": sender,
        "subject": subject,
        "received": str(received or ""),
        "message_id": message_id or "",
        "attachments": attachments,
        "attachment_count": len(attachments),
        "size_bytes": raw_size,
    }


def triage_file(path: Path, *, today: date | None = None) -> dict[str, Any]:
    raw = Path(path).read_bytes()
    message = email.message_from_bytes(raw, policy=policy.default)
    return triage_message(message, raw_size=len(raw), today=today)


def census(paths: Iterable[Path], *, today: date | None = None) -> dict[str, Any]:
    """Class totals, redundant candidates and the record list — read-only."""
    records = [triage_file(path, today=today) for path in paths]
    by_class: dict[str, dict[str, int]] = {}
    for record in records:
        bucket = by_class.setdefault(record["class"], {"count": 0, "bytes": 0})
        bucket["count"] += 1
        bucket["bytes"] += record["size_bytes"]
    redundant = [record for record in records if record["redundant"]]
    senders: dict[str, int] = {}
    for record in records:
        key = record["sender"] or "unknown"
        senders[key] = senders.get(key, 0) + record["size_bytes"]
    return {
        "schema": SCHEMA,
        "messages": len(records),
        "bytes": sum(record["size_bytes"] for record in records),
        "by_class": by_class,
        "redundant": {
            "count": len(redundant),
            "bytes": sum(record["size_bytes"] for record in redundant),
        },
        "top_senders": [
            {"sender": sender, "bytes": size}
            for sender, size in sorted(senders.items(), key=lambda item: -item[1])[:10]
        ],
        "records": records,
    }


def write_collation(report: dict[str, Any], out_dir: Path) -> Path:
    """Write the text-only collation record set as JSONL (feed/spool friendly)."""
    target = Path(out_dir).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%S")
    path = target / f"mail-collation-{stamp}.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for record in report["records"]:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    return path

