"""Email triage: classification, periods, redundancy, census and collation."""
from __future__ import annotations

import json
from datetime import date
from email.message import EmailMessage

from app.services import email_triage as triage

TODAY = date(2026, 12, 1)


def eml(path, *, subject, sender="shop@example.com", body="Body text.", headers=None, attach=None):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "me@example.com"
    message["Subject"] = subject
    message["Date"] = "Mon, 30 Nov 2026 09:00:00 +0800"
    message["Message-ID"] = f"<{abs(hash(subject))}@example.com>"
    for key, value in (headers or {}).items():
        message[key] = value
    message.set_content(body)
    if attach:
        message.add_attachment(attach.encode(), maintype="text", subtype="csv", filename="report.csv")
    path.write_bytes(message.as_bytes())
    return path


def test_daily_sales_report_is_a_report_with_a_period(tmp_path):
    path = eml(tmp_path / "a.eml", subject="Daily sales report", body="Sales today: $4,120 · Orders: 31")

    record = triage.triage_file(path, today=TODAY)

    assert record["class"] == "report"
    assert record["period"] == "daily"
    assert "$4,120" in record["summary"]
    assert record["uid"].startswith("eml-")


def test_monthly_part_summary_sets_scope(tmp_path):
    path = eml(tmp_path / "b.eml", subject="Monthly sales summary — part one")

    record = triage.triage_file(path, today=TODAY)

    assert record["period"] == "monthly"
    assert record["scope"] == "part"


def test_web_statistics_are_stats(tmp_path):
    path = eml(tmp_path / "c.eml", subject="Weekly web analytics", body="Visitors: 1,204 · Bounce 41%")

    record = triage.triage_file(path, today=TODAY)

    assert record["class"] == "stats"
    assert record["period"] == "weekly"


def test_invoice_is_evidence(tmp_path):
    path = eml(tmp_path / "d.eml", subject="Tax invoice INV-2041", sender="billing@vendor.example")

    assert triage.triage_file(path, today=TODAY)["class"] == "invoice"


def test_confirmation_with_a_future_date_is_kept(tmp_path):
    path = eml(tmp_path / "e.eml", subject="Booking confirmation", body="Your appointment is 2026-12-15 at 10:00")

    record = triage.triage_file(path, today=TODAY)

    assert record["class"] == "confirmation"
    assert record["redundant"] is False


def test_notification_for_a_past_event_is_redundant(tmp_path):
    path = eml(tmp_path / "f.eml", subject="Reminder: scheduled maintenance", body="Window: 2026-11-05 02:00 UTC")

    record = triage.triage_file(path, today=TODAY)

    assert record["class"] == "notification"
    assert record["redundant"] is True
    assert "passed" in record["redundant_reason"]


def test_notification_marked_cancelled_is_redundant(tmp_path):
    path = eml(tmp_path / "g.eml", subject="Status update", body="This outage has been resolved.")

    record = triage.triage_file(path, today=TODAY)

    assert record["redundant"] is True
    assert "resolved" in record["redundant_reason"]


def test_newsletter_is_noise(tmp_path):
    path = eml(
        tmp_path / "h.eml",
        subject="Big sale ends tonight",
        headers={"List-Unsubscribe": "<https://example.com/u>"},
    )

    assert triage.triage_file(path, today=TODAY)["class"] == "noise"


def test_personal_mail_stays_personal(tmp_path):
    path = eml(tmp_path / "i.eml", subject="Lunch on Friday?", sender="Jane Doe <jane@example.com>")

    assert triage.triage_file(path, today=TODAY)["class"] == "personal"


def test_attachments_are_named_not_embedded(tmp_path):
    path = eml(tmp_path / "j.eml", subject="Daily sales report", attach="a,b\n1,2\n")

    record = triage.triage_file(path, today=TODAY)

    assert record["attachments"] == ["report.csv"]
    assert record["attachment_count"] == 1
    assert "a,b" not in json.dumps(record)


def test_census_totals_and_redundancy(tmp_path):
    eml(tmp_path / "1.eml", subject="Daily sales report")
    eml(tmp_path / "2.eml", subject="Tax invoice 9")
    eml(tmp_path / "3.eml", subject="Reminder: maintenance", body="2026-11-05 02:00 UTC")

    report = triage.census(sorted(tmp_path.glob("*.eml")), today=TODAY)

    assert report["messages"] == 3
    assert report["by_class"]["report"]["count"] == 1
    assert report["by_class"]["invoice"]["count"] == 1
    assert report["redundant"]["count"] == 1
    assert report["by_class"]["report"]["bytes"] > 0


def test_collation_writes_jsonl(tmp_path):
    eml(tmp_path / "1.eml", subject="Weekly web analytics")
    report = triage.census(sorted(tmp_path.glob("*.eml")), today=TODAY)

    path = triage.write_collation(report, tmp_path / "collation")

    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 1
    assert lines[0]["class"] == "stats"
