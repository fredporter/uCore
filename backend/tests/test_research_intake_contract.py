"""K02/C13 research intake contract: identity, licence, evidence shape, layers."""
from __future__ import annotations

import pytest

from app.services.markdown_import_pipeline import (
    classify_licence,
    extract_html_metadata,
    normalize_source_url,
    payload_sha256,
    web_source_uid,
)


def test_normalize_source_url_lowercases_scheme_and_host_only():
    assert normalize_source_url("HTTPS://Example.COM/A/b?Q=1#frag") == "https://example.com/A/b?Q=1"


def test_normalize_source_url_strips_default_ports_keeps_custom():
    assert normalize_source_url("http://EXAMPLE.com:80/a") == "http://example.com/a"
    assert normalize_source_url("https://example.com:443/a") == "https://example.com/a"
    assert normalize_source_url("https://example.com:8443/a") == "https://example.com:8443/a"
    assert normalize_source_url("https://example.com") == "https://example.com/"


def test_web_source_uid_is_stable_across_equivalent_urls():
    assert web_source_uid("https://Example.com:443/guide#top") == web_source_uid("https://example.com/guide")
    assert web_source_uid("https://example.com/guide").startswith("web:")
    assert web_source_uid("https://example.com/a") != web_source_uid("https://example.com/b")


@pytest.mark.parametrize("raw,licence,redistribution", [
    ("CC-BY-4.0", "CC-BY-4.0", "allowed"),
    ("cc by", "CC-BY-4.0", "allowed"),
    ("CC0", "CC0-1.0", "allowed"),
    ("public domain", "public-domain", "allowed"),
    ("https://creativecommons.org/licenses/by/4.0/", "CC-BY-4.0", "allowed"),
    ("https://creativecommons.org/publicdomain/zero/1.0/", "public-domain", "allowed"),
    ("MIT", "MIT", "unknown"),
    ("CC-BY-SA-4.0", "CC-BY-SA-4.0", "unknown"),
    ("All rights reserved", "unknown", "unknown"),
    ("", "unknown", "unknown"),
    (None, "unknown", "unknown"),
])
def test_classify_licence(raw, licence, redistribution):
    assert classify_licence(raw) == (licence, redistribution)


def test_extract_html_metadata_records_only_declared_fields():
    html = (
        '<meta name="author" content="Ada Lovelace">'
        '<meta property="article:published_time" content="2026-01-02T03:04:05Z">'
        '<link rel="license" href="https://creativecommons.org/licenses/by/4.0/">'
        "<p>Body</p>"
    )
    assert extract_html_metadata(html) == {
        "author": "Ada Lovelace",
        "published": "2026-01-02T03:04:05Z",
        "licence": "CC-BY-4.0",
        "redistribution": "allowed",
    }


def test_extract_html_metadata_absent_fields_are_explicit_unknowns():
    metadata = extract_html_metadata("<html><body><p>No declarations.</p></body></html>")
    assert metadata == {"licence": "unknown", "redistribution": "unknown"}
    assert "author" not in metadata and "published" not in metadata


def test_extract_html_metadata_time_datetime_and_meta_licence():
    html = (
        '<meta name="license" content="CC0-1.0">'
        '<time datetime="2026-02-03">Feb 3</time>'
    )
    metadata = extract_html_metadata(html)
    assert metadata["published"] == "2026-02-03"
    assert metadata["licence"] == "CC0-1.0"
    assert metadata["redistribution"] == "allowed"


def test_payload_sha256_matches_hashlib():
    import hashlib

    assert payload_sha256("<html>deed</html>") == hashlib.sha256(b"<html>deed</html>").hexdigest()


# ── S2/S3/S4: worker behaviour ──────────────────────────────────────

from types import SimpleNamespace  # noqa: E402

from app.core.canon_guard import CanonWriteDenied  # noqa: E402
from app.core.settings import settings  # noqa: E402
from app.flow import binder_engine  # noqa: E402
from app.services.doclang_bridge import extract_frontmatter  # noqa: E402
from app.services.markdown_import_pipeline import check_intake_markdown  # noqa: E402
from app.services.research_queue import ResearchQueue  # noqa: E402


@pytest.fixture()
def vaults(tmp_path, monkeypatch):
    user = tmp_path / "Vault"
    shared = tmp_path / "Shared"
    (user / "Binders" / "fieldwork").mkdir(parents=True)
    (user / "Binders" / "fieldwork" / "binder.json").write_text('{"id":"fieldwork"}')
    user.mkdir(parents=True, exist_ok=True)
    shared.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "vault_root", user)
    monkeypatch.setattr(settings, "shared_vault_root", shared)
    monkeypatch.setattr(settings, "public_vault_root", tmp_path / "Public")
    monkeypatch.setattr(binder_engine, "VAULT_ROOT", user)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", user / "Binders")
    return user, shared


def _job(job_id="j-1", url="https://example.com/guide", binder="fieldwork", layer="user"):
    return SimpleNamespace(
        id=job_id, url=url, binder=binder, tags=[], mission_id=None, vault_layer=layer,
    )


HTML_V1 = (
    '<html><head><title>Guide</title><meta name="author" content="Ada">'
    '<meta property="article:published_time" content="2026-01-02T00:00:00Z">'
    '<link rel="license" href="https://creativecommons.org/licenses/by/4.0/">'
    "</head><body><p>Original evidence text.</p></body></html>"
)
HTML_V2 = HTML_V1.replace("Original evidence text.", "Revised evidence text.")


def test_save_document_evidence_shape_and_metadata(vaults):
    user, _shared = vaults
    result = ResearchQueue._save_document(
        _job(), "Guide", "Desc", "Model words.", payload=HTML_V1,
        final_url="https://example.com/guide", retrieved_text="Original evidence text.",
        page_meta={"author": "Ada", "published": "2026-01-02T00:00:00Z",
                   "licence": "CC-BY-4.0", "redistribution": "allowed"},
    )
    docs = user / "Binders" / "fieldwork" / "docs"
    files = [p for p in docs.glob("*.md") if p.name != "CITATIONS.md"]
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    front, body = extract_frontmatter(text)
    assert front["uid"] == web_source_uid("https://example.com/guide")
    assert front["source_revision"] == payload_sha256(HTML_V1)
    assert front["intake"]["payload_sha256"] == payload_sha256(HTML_V1)
    assert front["author"] == "Ada" and front["published"] == "2026-01-02T00:00:00Z"
    assert front["licence"] == "CC-BY-4.0" and front["redistribution"] == "allowed"
    assert front["vault_layer"] == "user"
    assert "## Retrieved text" in body and "Original evidence text." in body
    assert "## Summary" in body and "unverified" in body and "Model words." in body
    assert body.index("## Retrieved text") < body.index("## Summary")
    assert check_intake_markdown(text) == ("complete", [])
    assert result["duplicate"] is False and result["uid"] == front["uid"]
    assert result["source_revision"] == front["source_revision"]


def test_save_document_unknown_licence_is_explicit(vaults):
    user, _shared = vaults
    ResearchQueue._save_document(
        _job(), "Plain", "", "Summary.", payload="<p>hi</p>",
        final_url="https://example.com/plain", retrieved_text="hi",
    )
    docs = user / "Binders" / "fieldwork" / "docs"
    files = [p for p in docs.glob("*.md") if p.name != "CITATIONS.md"]
    front, _ = extract_frontmatter(files[0].read_text(encoding="utf-8"))
    assert front["licence"] == "unknown" and front["redistribution"] == "unknown"
    assert "author" not in front and "published" not in front


def test_find_existing_capture_exact_duplicate_and_revision(vaults):
    ResearchQueue._save_document(
        _job("j-1"), "Guide", "", "S1.", payload=HTML_V1,
        final_url="https://example.com/guide", retrieved_text="Original evidence text.",
    )
    hit = ResearchQueue._find_existing_capture(
        _job("j-2"), "https://example.com/guide",
        web_source_uid("https://example.com/guide"), payload_sha256(HTML_V1),
    )
    assert hit is not None and hit["duplicate"] is True and hit["file"].endswith(".md")
    miss = ResearchQueue._find_existing_capture(
        _job("j-3"), "https://example.com/guide",
        web_source_uid("https://example.com/guide"), payload_sha256(HTML_V2),
    )
    assert miss is None
    flagged = ResearchQueue._find_existing_capture(
        _job("j-4", url="https://example.com/other"), "https://example.com/other",
        web_source_uid("https://example.com/other"), payload_sha256(HTML_V1),
    )
    assert flagged is not None and flagged.get("content_duplicate_of")


def test_revision_saves_new_file_same_uid_first_untouched(vaults):
    user, _shared = vaults
    docs = user / "Binders" / "fieldwork" / "docs"
    r1 = ResearchQueue._save_document(
        _job("j-1"), "Guide", "", "S1.", payload=HTML_V1,
        final_url="https://example.com/guide", retrieved_text="Original evidence text.",
    )
    first = docs / r1["file"].split("/")[-1]
    first_bytes = first.read_bytes()
    r2 = ResearchQueue._save_document(
        _job("j-2"), "Guide", "", "S2.", payload=HTML_V2,
        final_url="https://example.com/guide", retrieved_text="Revised evidence text.",
    )
    assert r1["uid"] == r2["uid"]
    assert r1["source_revision"] != r2["source_revision"]
    assert r1["file"] != r2["file"]
    assert first.read_bytes() == first_bytes
    assert len([p for p in docs.glob("*.md") if p.name != "CITATIONS.md"]) == 2
    assert (docs / "CITATIONS.md").read_text(encoding="utf-8").count("Guide") == 2


def test_save_document_idempotent_for_same_job_and_citation(vaults):
    user, _shared = vaults
    job = _job("stable-job")
    r1 = ResearchQueue._save_document(
        job, "Guide", "", "S1.", payload=HTML_V1,
        final_url="https://example.com/guide", retrieved_text="Original evidence text.",
    )
    docs = user / "Binders" / "fieldwork" / "docs"
    target = docs / r1["file"].split("/")[-1]
    original = target.read_text(encoding="utf-8")
    r2 = ResearchQueue._save_document(
        job, "Guide", "", "Different summary.", payload=HTML_V1,
        final_url="https://example.com/guide", retrieved_text="Original evidence text.",
    )
    assert r1["file"] == r2["file"]
    assert target.read_text(encoding="utf-8") == original
    assert (docs / "CITATIONS.md").read_text(encoding="utf-8").count("job stable-job") == 1



def test_shared_layer_routes_under_shared_root(vaults):
    _user, shared = vaults
    result = ResearchQueue._save_document(
        _job("j-shared", binder="team", layer="shared"), "Team note", "", "S.",
        payload=HTML_V1, final_url="https://example.com/guide",
        retrieved_text="Original evidence text.",
    )
    saved = shared / "team" / result["file"].split("/")[-1]
    assert saved.is_file()
    front, _ = extract_frontmatter(saved.read_text(encoding="utf-8"))
    assert front["vault_layer"] == "shared"
    assert result["vault_layer"] == "shared"


@pytest.mark.asyncio
async def test_public_layer_refused_at_enqueue_lookup_and_save(vaults):
    queue = ResearchQueue(vaults[0].parent / "queue.db")
    with pytest.raises(CanonWriteDenied):
        await queue.enqueue(url="https://example.com/x", binder="fieldwork", vault_layer="public")
    forged = _job("forged", layer="public")
    with pytest.raises((CanonWriteDenied, ValueError)):
        ResearchQueue._find_existing_capture(
            forged, "https://example.com/guide",
            web_source_uid("https://example.com/guide"), payload_sha256(HTML_V1),
        )
    with pytest.raises((CanonWriteDenied, ValueError)):
        ResearchQueue._save_document(
            forged, "Guide", "", "S.", payload=HTML_V1,
            final_url="https://example.com/guide", retrieved_text="x",
        )
    with pytest.raises((CanonWriteDenied, ValueError)):
        ResearchQueue._layer_root("public")


@pytest.mark.asyncio
async def test_research_start_public_layer_is_403(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    from aiohttp.test_utils import make_mocked_request

    from app.api import research_api

    monkeypatch.setattr(research_api, "_queue", None)
    request = make_mocked_request("POST", "/api/research/start")
    request.json = AsyncMock(return_value={
        "url": "https://example.com", "binder": "x", "vault_layer": "public",
    })
    response = await research_api.handle_research_start(request)
    assert response.status == 403


@pytest.mark.asyncio
async def test_research_start_shared_layer_echoes_layer(tmp_path, monkeypatch):
    import json as _json
    from unittest.mock import AsyncMock

    from aiohttp.test_utils import make_mocked_request

    from app.api import research_api

    queue = ResearchQueue(tmp_path / "q.db")
    monkeypatch.setattr(research_api, "_queue", queue)
    request = make_mocked_request("POST", "/api/research/start")
    request.json = AsyncMock(return_value={
        "url": "https://example.com", "binder": "team", "vault_layer": "shared",
    })
    response = await research_api.handle_research_start(request)
    assert response.status == 200
    payload = _json.loads(response.text)
    assert payload["vault_layer"] == "shared"
    status = await queue.status(payload["job_id"])
    assert status["vault_layer"] == "shared"
    await queue.stop()


def test_unified_queue_carries_duplicate_and_revision():
    from app.services.unified_queue import normalize_research_job

    receipt = normalize_research_job({
        "id": "j-1", "url": "https://example.com/guide", "binder": "fieldwork",
        "state": "completed", "progress": 100, "attempts": 1, "mission_id": None,
        "result": '{"file": "/v/x.md", "binder": "fieldwork", "duplicate": true, '
                  '"uid": "web:abc", "source_revision": "def", "vault_layer": "shared", '
                  '"licence": "unknown"}',
    })
    ref = receipt["result_ref"]
    assert ref["duplicate"] is True
    assert ref["uid"] == "web:abc" and ref["source_revision"] == "def"
    assert ref["vault_layer"] == "shared" and ref["licence"] == "unknown"


