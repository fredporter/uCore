"""K10 S1 pure curation core: deterministic stages over a synthetic batch.

Fixtures live under ``tmp_path`` roots injected via the ``roots`` seam; the
production default resolves ``settings.vault_paths()`` server-side. Sources
must be byte-identical after every stage (dry-run only).
"""
from __future__ import annotations

import hashlib

import pytest

from app.services import curation_pipeline as cur
from app.services.markdown_import_pipeline import payload_sha256, web_source_uid

SOURCE_URL = "https://Example.com:443/guide?utm=1#frag"
CAPTURED_AT = "2026-12-01T10:00:00+00:00"


def _intake(source: str, kind: str, body: str) -> str:
    return (
        "schema_version: 1\n"
        f"source_kind: {kind}\n"
        f"source: {source}\n"
        f"captured_at: {CAPTURED_AT}\n"
        f"payload_sha256: {payload_sha256(body)}\n"
    )


@pytest.fixture()
def vaults(tmp_path):
    user = tmp_path / "vault"
    shared = tmp_path / "shared"
    user.mkdir()
    shared.mkdir()
    return {"user": user, "shared": shared, "public": tmp_path / "public"}


def _write(root, rel: str, text: str):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


LICENSED_BODY = "# Licensed guide\n\nStable body text.\n"
LICENSED_USER = (
    "---\ntitle: Licensed guide\nlicence: CC-BY-4.0\n"
    f"intake:\n{_intake(SOURCE_URL, 'web', LICENSED_BODY.strip())}"
    "---\n\n" + LICENSED_BODY
)
LICENSED_COPY = LICENSED_USER  # exact content duplicate, different ref
SHARED_SEED = (
    "---\ntitle: Seed note\nlicence: public-domain\n---\n\n# Seed note\n\nBody.\n"
)
UNLICENSED = "---\ntitle: Mystery\n---\n\n# Mystery\n\nNo licence declared.\n"
LEAK = (
    "---\ntitle: Leaky\nlicence: CC0-1.0\n---\n\n"
    "# Leaky\n\nToken sk-1234567890abcdefghijKL inside.\n"
)


def _batch(vaults):
    _write(vaults["user"], "guide.md", LICENSED_USER)
    _write(vaults["user"], "guide-copy.md", LICENSED_COPY)
    _write(vaults["shared"], "seed.md", SHARED_SEED)
    _write(vaults["user"], "mystery.md", UNLICENSED)
    _write(vaults["user"], "leaky.md", LEAK)
    return [
        {"root": "user", "path": "guide.md"},
        {"root": "user", "path": "guide-copy.md"},
        {"root": "shared", "path": "seed.md"},
        {"root": "user", "path": "mystery.md"},
        {"root": "user", "path": "leaky.md"},
    ]


def _by_ref(report):
    return {item["ref"]: item for item in report["items"]}


def _source_hashes(vaults):
    out = {}
    for root_name in ("user", "shared"):
        for path in sorted(vaults[root_name].rglob("*")):
            if path.is_file():
                out[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def test_same_batch_twice_identical_digest_and_diff(vaults):
    refs = _batch(vaults)
    first = cur.run_pipeline(refs, roots=vaults)
    second = cur.run_pipeline(list(reversed(refs)), roots=vaults)
    assert first["schema"] == "ucore.curation/1" and first["dry_run"] is True
    assert first["digest"] == second["digest"]
    assert [i["diff"] for i in first["items"]] == [i["diff"] for i in second["items"]]
    assert first["summary"] == second["summary"]
    # Deterministic order regardless of input order.
    assert [i["ref"] for i in first["items"]] == sorted(i["ref"] for i in first["items"])


def test_normalize_re_render_is_byte_stable(vaults):
    _write(vaults["user"], "guide.md", LICENSED_USER)
    refs = [{"root": "user", "path": "guide.md"}]
    stage = cur.stage_normalize(refs, roots=vaults)
    assert stage[0]["normalized_sha256"]
    # Re-normalizing the pipeline's own output reproduces it exactly.
    item = cur.resolve_refs(refs, roots=vaults)[0]
    rendered = cur.normalize_text({**item, "_text": _rendered(vaults, stage)})
    assert hashlib.sha256(rendered.encode()).hexdigest() == stage[0]["normalized_sha256"]


def _rendered(vaults, stage) -> str:
    # The stage diff is the only carrier in pass 1; recover rendered text by
    # re-running normalize on a loaded item (internal _normalized_text).
    items = cur._load_items([{"root": "user", "path": "guide.md"}], roots=vaults)
    return items[0]["_normalized_text"] if "_normalized_text" in items[0] else cur.normalize_text(items[0])


def test_duplicate_flagged_and_unlicensed_needs_attention(vaults):
    refs = _batch(vaults)
    report = cur.run_pipeline(refs, roots=vaults)
    items = _by_ref(report)
    # Canonical occurrence is the first by sorted ref ("guide-copy" < "guide.").
    copy = items["user:guide-copy.md"]
    assert copy["duplicate"] is False
    assert copy["content_duplicate_of"] is None
    guide = items["user:guide.md"]
    assert guide["duplicate"] is True
    assert guide["content_duplicate_of"] == "user:guide-copy.md"
    mystery = items["user:mystery.md"]
    assert mystery["label"] == "needs-attention"
    assert mystery["status"] == "error"
    assert "licence_unknown" in mystery["errors"]
    assert items["shared:seed.md"]["label"] == "seed"
    assert items["user:guide.md"]["label"] == "shared"
    assert items["user:guide.md"]["uid"] == web_source_uid(SOURCE_URL)
    assert report["summary"]["duplicates"] == 1
    assert report["summary"]["by_label"]["needs-attention"] == 1


def test_credential_leak_is_validate_error(vaults):
    refs = _batch(vaults)
    report = cur.run_pipeline(refs, roots=vaults)
    leaky = _by_ref(report)["user:leaky.md"]
    assert leaky["status"] == "error"
    assert any("preflight_error" in e for e in leaky["errors"])


def test_zero_writes_to_source_roots(vaults):
    refs = _batch(vaults)
    before = _source_hashes(vaults)
    cur.run_pipeline(refs, roots=vaults)
    assert _source_hashes(vaults) == before


def test_traversal_refused(vaults):
    _batch(vaults)
    with pytest.raises(cur.CurationRefused, match="traversal"):
        cur.stage_inventory([{"root": "user", "path": "../outside.md"}], roots=vaults)


def test_absolute_path_refused(vaults):
    _batch(vaults)
    with pytest.raises(cur.CurationRefused, match="relative"):
        cur.stage_inventory([{"root": "user", "path": "/etc/passwd"}], roots=vaults)


def test_public_canon_root_refused(vaults):
    _batch(vaults)
    with pytest.raises(cur.CurationRefused, match="canon"):
        cur.stage_inventory([{"root": "public", "path": "guide.md"}], roots=vaults)


def test_symlink_refused(vaults):
    target = _write(vaults["user"], "real.md", "# Real\n")
    link = vaults["user"] / "link.md"
    link.symlink_to(target)
    with pytest.raises(cur.CurationRefused, match="Symlink"):
        cur.stage_inventory([{"root": "user", "path": "link.md"}], roots=vaults)


def test_missing_and_directory_refused(vaults):
    _batch(vaults)
    with pytest.raises(cur.CurationRefused, match="not an existing file"):
        cur.stage_inventory([{"root": "user", "path": "nope.md"}], roots=vaults)
    with pytest.raises(cur.CurationRefused, match="traversal"):
        cur.stage_inventory([{"root": "user", "path": "."}], roots=vaults)


def test_batch_caps_refused(vaults):
    _batch(vaults)
    with pytest.raises(cur.CurationRefused, match="at least one"):
        cur.stage_inventory([], roots=vaults)
    many = [{"root": "user", "path": f"guide-{n}.md"} for n in range(cur.MAX_BATCH_ITEMS + 1)]
    with pytest.raises(cur.CurationRefused, match="capped"):
        cur.stage_inventory(many, roots=vaults)


def test_stage_functions_match_pipeline_items(vaults):
    refs = _batch(vaults)
    inventory = cur.stage_inventory(refs, roots=vaults)
    assert all(i["sha256"] and i["size"] > 0 for i in inventory)
    assert all(len(i["sha256"]) == 64 for i in inventory)
    normalized = cur.stage_normalize(refs, roots=vaults)
    guide = next(i for i in normalized if i["ref"] == "user:guide.md")
    assert guide["changed"] is True and guide["diff"].startswith("---")
    classified = cur.stage_classify(refs, roots=vaults)
    assert next(i for i in classified if i["ref"] == "shared:seed.md")["label"] == "seed"
    reconciled = cur.stage_reconcile(refs, roots=vaults)
    assert sum(1 for i in reconciled if i["duplicate"]) == 1
    validated = cur.stage_validate(refs, roots=vaults)
    assert next(i for i in validated if i["ref"] == "user:mystery.md")["label"] == "needs-attention"
