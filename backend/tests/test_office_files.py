"""Local office handoff: path safety, Marp import and the Vault archive."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from app.services import local_mail_intake, office_handoff, office_import

PPT = "http://schemas.openxmlformats.org/presentationml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"


def deck(*paragraphs: str) -> bytes:
    """Build a minimal one-slide PowerPoint OOXML package."""
    slide = "".join(
        f'<a:p><a:r><a:t>{text}</a:t></a:r></a:p>' for text in paragraphs
    )
    entries = {
        "ppt/presentation.xml": (
            f'<p:presentation xmlns:p="{PPT}" xmlns:r="{REL}">'
            f'<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
            f"</p:presentation>"
        ),
        "ppt/_rels/presentation.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId2" Type="{REL}/slide" Target="slides/slide1.xml"/>'
            "</Relationships>"
        ),
        "ppt/slides/slide1.xml": (
            f'<p:sld xmlns:p="{PPT}" xmlns:a="{DRAW}">'
            f"<p:cSld><p:spTree><p:sp><p:txBody>{slide}</p:txBody></p:sp></p:spTree></p:cSld>"
            f"</p:sld>"
        ),
    }
    buffer = BytesIO()
    with ZipFile(buffer, "w") as package:
        for name, value in entries.items():
            package.writestr(name, value)
    return buffer.getvalue()


@pytest.fixture
def vault(tmp_path, monkeypatch):
    root = tmp_path / "Personal"
    root.mkdir()
    monkeypatch.setattr(office_handoff, "_root", lambda source: root)
    monkeypatch.setattr(local_mail_intake, "_root", lambda source: root)
    monkeypatch.setattr(local_mail_intake, "profile_feed_path", lambda owner: tmp_path / "feed.db")
    return root


def test_to_marp_keeps_slides_and_escapes_text():
    markdown = office_import.to_marp(deck("Release *plan*", "Second [item]"))

    assert markdown.startswith("---\nmarp: true\n---\n")
    assert "# Release \\*plan\\*" in markdown
    assert "Second \\[item\\]" in markdown


def test_to_marp_rejects_a_non_powerpoint_package():
    with pytest.raises(ValueError, match="PowerPoint OOXML"):
        office_import.to_marp(b"not a deck")


def test_convert_office_requires_an_installed_converter():
    with pytest.raises(ValueError, match="Install LibreOffice"):
        office_import.convert_office(None, "deck.key", b"data", "pptx")


@pytest.mark.parametrize(
    "relative",
    ["", "/absolute", "..", ".hidden/file.md", "folder/../escape.md"],
)
def test_cloud_paths_stay_visible_and_relative(tmp_path, relative):
    with pytest.raises(ValueError):
        office_handoff._cloud_path(tmp_path, relative)


def test_cloud_paths_are_relative_to_the_synced_folder(tmp_path):
    folder = tmp_path / "Handoff"
    folder.mkdir()

    assert office_handoff._cloud_path(folder, "Deck.md") == folder / "Deck.md"

    (folder / "link").symlink_to(tmp_path)
    with pytest.raises(ValueError, match="symbolic links"):
        office_handoff._cloud_path(folder, "link/Deck.md")


def test_intake_archives_the_source_and_is_repeatable(vault):
    root = vault.parent / "Drive"
    root.mkdir()
    (root / "Plan.md").write_text("# Plan\n", encoding="utf-8")

    first = office_handoff.exchange(root, "ICloud", "owner-1", "Plan.md", "intake", None)
    second = office_handoff.exchange(root, "ICloud", "owner-1", "Plan.md", "intake", None)

    archived = vault / first["path"].lstrip("/")
    assert archived.is_file()
    assert (archived.parent / "Originals" / "Plan.md").read_text(encoding="utf-8") == "# Plan\n"
    assert second["path"] == first["path"]
    assert len(list(archived.parent.parent.iterdir())) == 1


def test_publish_requires_the_current_intake_and_writes_a_companion(vault):
    root = vault.parent / "Drive"
    root.mkdir()
    source = root / "Plan.md"
    source.write_text("# Plan\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Intake the current source version"):
        office_handoff.exchange(root, "ICloud", "owner-1", "Plan.md", "publish", None)

    office_handoff.exchange(root, "ICloud", "owner-1", "Plan.md", "intake", None)
    published = office_handoff.exchange(root, "ICloud", "owner-1", "Plan.md", "publish", None)

    companion = root / published["companion"]
    assert companion.read_text(encoding="utf-8") == "# Plan\n"
    assert published["state"] == "written_to_local_folder"

    source.write_text("# Changed\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Intake the current source version"):
        office_handoff.exchange(root, "ICloud", "owner-1", "Plan.md", "publish", None)


def test_intake_rejects_a_missing_source(vault):
    root = vault.parent / "Drive"
    root.mkdir()

    with pytest.raises(ValueError, match="Download the source file"):
        office_handoff.exchange(root, "ICloud", "owner-1", "Missing.md", "intake", None)


def test_eml_intake_preserves_the_original_and_projects_to_the_feed(vault):
    message = (
        b"From: Alice <alice@example.com>\r\n"
        b"To: Bob <bob@example.com>\r\n"
        b"Subject: Q4 plan\r\n"
        b"Date: Mon, 30 Nov 2026 09:00:00 +0800\r\n"
        b"Message-ID: <plan@example.com>\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n"
        b"\r\n"
        b"Ship the local intake round.\r\n"
    )

    result = local_mail_intake.import_eml("owner-1", message)

    document = vault / result["path"].lstrip("/")
    assert document.is_file()
    assert "Q4 plan" in document.read_text(encoding="utf-8")
    assert (document.parent / "Originals" / "Message.eml").read_bytes() == message

    from app.services.feed_store import FeedServer

    feed = FeedServer(str(vault.parent / "feed.db"))
    try:
        activity = feed.get_activity(result["activity_id"])
    finally:
        feed.close()
    assert activity and activity["title"] == "Q4 plan"
    assert activity["metadata"] and "Mail Archive" in activity["metadata"]


def test_eml_intake_rejects_a_file_without_headers(vault):
    with pytest.raises(ValueError, match="does not contain an email"):
        local_mail_intake.import_eml("owner-1", b"just some bytes")
