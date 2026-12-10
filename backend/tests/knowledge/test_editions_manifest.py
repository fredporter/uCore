"""Edition manifest contract tests.

Each validation rule has a passing fixture and a failing fixture that names the
offending field, so a broken publisher manifest reports where it broke.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.knowledge.editions import (
    EDITION_SCHEMA,
    EditionManifestError,
    describe_edition,
    load_manifest,
    manifest_digest,
    validate_manifest,
)

ARTICLES = {
    "survival/water-purification.md": b"# Water purification\n\nBoil water.\n",
    "survival/fire.md": b"# Fire\n\nDry tinder first.\n",
    "astronomy/night-sky.md": b"# Night sky\n\nFind Polaris.\n",
}


def _payload(tmp_path: Path) -> Path:
    root = tmp_path / "payload"
    for rel, data in ARTICLES.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def _licence(
    licence_id: str = "CC0-1.0",
    redistribution: str = "allowed",
    attribution: str = "Not required",
) -> dict:
    return {"id": licence_id, "redistribution": redistribution, "attribution": attribution}


def _file(path: str = "survival/water-purification.md", **overrides) -> dict:
    data = ARTICLES.get(path, b"")
    entry = {
        "path": path,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "licence": "CC0-1.0",
        "source": "uCore-Publish",
        "review_status": "reviewed",
    }
    entry.update(overrides)
    return entry


def _pack(
    pack_id: str = "core-base",
    files: list[dict] | None = None,
    *,
    edition: str = "core",
    depends_on: list[str] | None = None,
    licences: list[dict] | None = None,
) -> dict:
    entries = files if files is not None else [_file()]
    total = sum(entry.get("bytes", 0) for entry in entries if isinstance(entry.get("bytes"), int))
    return {
        "pack_id": pack_id,
        "edition": edition,
        "depends_on": list(depends_on or []),
        "download_bytes": total,
        "installed_bytes": total,
        "licences": licences if licences is not None else [_licence()],
        "files": entries,
    }


def _readers(topics: list[str] | None = None, *, page_map: list[dict] | None = None) -> dict:
    """Declare both readers over the same topic ids, as the contract requires."""
    ids = list(topics or ["survival"])
    if page_map is None:
        page_map = [
            {"topic": topic_id, "page": 200 + (100 * index), "colour": 3}
            for index, topic_id in enumerate(ids)
        ]
    return {
        "modern": {"topics": ids, "min_version": "1.0"},
        "teletext": {"page_map": page_map},
    }


def _manifest(
    packs: list[dict] | None = None,
    *,
    edition: str = "core",
    topics: list[dict] | None = None,
    readers: dict | None = None,
) -> dict:
    manifest = {
        "schema": EDITION_SCHEMA,
        "edition_id": f"{edition.replace(':', '-')}-2026-12",
        "edition": edition,
        "version": "1.0.0",
        "released_at": "2026-12-01T00:00:00Z",
        "schema_version": 1,
        "reader_compatibility": {"modern": ">=1.0", "teletext": ">=1.0"},
        "mapping": {
            "topics": topics
            if topics is not None
            else [{"id": "survival", "title": "Survival", "path": "survival/water-purification.md"}]
        },
        "packs": packs if packs is not None else [_pack()],
    }
    if readers is not None:
        manifest["readers"] = readers
    return manifest


def test_core_essential_complete_and_interest_fixtures_pass(tmp_path: Path):
    payload = _payload(tmp_path)
    for edition in ("core", "essential", "reference", "complete", "interest:astronomy"):
        manifest = _manifest(edition=edition)
        validated = validate_manifest(manifest, payload_root=payload)
        assert validated["edition"] == edition
        assert validated["totals"] == {
            "packs": 1,
            "files": 1,
            "bytes": len(ARTICLES["survival/water-purification.md"]),
        }
        assert validated["digest"] == manifest_digest(manifest)


def test_load_manifest_reads_payload_and_describes_edition(tmp_path: Path):
    payload = _payload(tmp_path)
    path = tmp_path / "core.json"
    path.write_text(json.dumps(_manifest()), encoding="utf-8")

    described = describe_edition(load_manifest(path, payload_root=payload))

    assert described["edition_id"] == "core-2026-12"
    assert described["packs"][0]["pack_id"] == "core-base"
    assert described["topics"] == ["survival"]
    assert described["licences"] == ["CC0-1.0"]
    assert described["totals"]["files"] == 1


def test_missing_manifest_file_names_the_field(tmp_path: Path):
    with pytest.raises(EditionManifestError, match=r"manifest: not found"):
        load_manifest(tmp_path / "absent.json")


def test_rule_schema_and_edition_are_named():
    with pytest.raises(EditionManifestError, match=r"^schema:"):
        validate_manifest({**_manifest(), "schema": "other/1"})
    with pytest.raises(EditionManifestError, match=r"^edition:"):
        validate_manifest({**_manifest(), "edition": "huge"})
    with pytest.raises(EditionManifestError, match=r"^edition_id:"):
        validate_manifest({**_manifest(), "edition_id": "Core Edition"})


def test_rule_absolute_and_parent_paths_are_refused():
    absolute = _manifest([_pack(files=[_file(path="/etc/passwd.md")])])
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.files\[0\]\.path"):
        validate_manifest(absolute)

    traversal = _manifest([_pack(files=[_file(path="../outside.md")])])
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.files\[0\]\.path"):
        validate_manifest(traversal)


def test_rule_symlink_outside_payload_root_is_refused(tmp_path: Path):
    payload = _payload(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("# Outside\n", encoding="utf-8")
    (payload / "survival" / "escape.md").symlink_to(outside)

    manifest = _manifest([_pack(files=[_file(path="survival/escape.md")])])
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.files\[0\]\.path"):
        validate_manifest(manifest, payload_root=payload)


def test_rule_digest_and_byte_totals_are_recomputed():
    bad_digest = _manifest([_pack(files=[_file(sha256="not-a-digest")])])
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.files\[0\]\.sha256"):
        validate_manifest(bad_digest)

    bad_total = _manifest()
    bad_total["packs"][0]["installed_bytes"] = 1
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.installed_bytes"):
        validate_manifest(bad_total)


def test_rule_licence_must_be_in_the_pack_inventory():
    manifest = _manifest([_pack(files=[_file(licence="CC-BY-4.0")])])
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.files\[0\]\.licence"):
        validate_manifest(manifest)


def test_rule_unknown_redistribution_is_candidate_only():
    candidate = _manifest(
        [_pack(licences=[_licence("unreviewed", redistribution="unknown")])]
    )
    candidate["packs"][0]["files"][0]["licence"] = "unreviewed"
    with pytest.raises(EditionManifestError, match=r"licences\[0\]\.id"):
        validate_manifest(candidate)

    validated = validate_manifest(candidate, release=False)
    assert validated["packs"][0]["licences"][0]["redistribution"] == "unknown"


def test_rule_pack_ids_dependencies_and_cycles():
    duplicate = _manifest([_pack(), _pack()])
    with pytest.raises(EditionManifestError, match=r"packs\[1\]\.pack_id"):
        validate_manifest(duplicate)

    unknown = _manifest([_pack(depends_on=["missing-pack"])])
    with pytest.raises(EditionManifestError, match=r"packs\[0\]\.depends_on"):
        validate_manifest(unknown)

    cycle = _manifest(
        [
            _pack(
                "pack-a",
                depends_on=["pack-b"],
                files=[_file("survival/water-purification.md")],
            ),
            _pack("pack-b", depends_on=["pack-a"], files=[_file("survival/fire.md")]),
        ]
    )
    with pytest.raises(EditionManifestError, match=r"dependency cycle"):
        validate_manifest(cycle)


def test_rule_shared_files_are_deduplicated_or_rejected():
    shared = _manifest(
        [
            _pack("pack-a", files=[_file("survival/water-purification.md")]),
            _pack("pack-b", files=[_file("survival/water-purification.md")]),
        ]
    )
    validated = validate_manifest(shared)
    assert validated["totals"]["files"] == 1

    conflict = _manifest(
        [
            _pack("pack-a", files=[_file("survival/water-purification.md")]),
            _pack("pack-b", files=[_file("survival/water-purification.md", bytes=2)]),
        ]
    )
    with pytest.raises(EditionManifestError, match=r"packs\[1\]\.files\[0\]\.path"):
        validate_manifest(conflict)


def test_rule_topics_are_unique_and_resolve_to_edition_files():
    duplicate = _manifest(
        topics=[
            {"id": "survival", "path": "survival/water-purification.md"},
            {"id": "survival", "path": "survival/fire.md"},
        ]
    )
    with pytest.raises(EditionManifestError, match=r"mapping\.topics\[1\]\.id"):
        validate_manifest(duplicate)

    unresolved = _manifest(topics=[{"id": "survival", "path": "survival/absent.md"}])
    with pytest.raises(EditionManifestError, match=r"mapping\.topics\[0\]\.path"):
        validate_manifest(unresolved)


def test_rule_both_readers_declare_the_same_topics(tmp_path: Path):
    payload = _payload(tmp_path)
    topics = [
        {"id": "survival", "path": "survival/water-purification.md"},
        {"id": "fire", "path": "survival/fire.md"},
    ]
    packs = [_pack(files=[_file("survival/water-purification.md"), _file("survival/fire.md")])]
    manifest = _manifest(packs, topics=topics, readers=_readers(["survival", "fire"]))

    validated = validate_manifest(manifest, payload_root=payload)

    assert validated["readers"]["modern"]["topics"] == ["survival", "fire"]
    assert [entry["page"] for entry in validated["readers"]["teletext"]["page_map"]] == [200, 300]
    assert validated["readers"]["teletext"]["page_map"][0] == {
        "topic": "survival",
        "page": 200,
        "colour": 3,
    }
    assert describe_edition(validated)["readers"] == ["modern", "teletext"]


def test_rule_single_reader_is_refused_by_name():
    readers = _readers()
    del readers["teletext"]
    with pytest.raises(EditionManifestError, match=r"^readers\.teletext:"):
        validate_manifest(_manifest(readers=readers))

    unknown = _readers()
    unknown["videotex"] = {"topics": ["survival"]}
    with pytest.raises(EditionManifestError, match=r"^readers\.videotex:"):
        validate_manifest(_manifest(readers=unknown))


def test_rule_teletext_page_needs_a_mapping_topic():
    readers = _readers(page_map=[{"topic": "weather", "page": 300, "colour": 2}])
    with pytest.raises(EditionManifestError, match=r"readers\.teletext\.page_map\[0\]\.topic"):
        validate_manifest(_manifest(readers=readers))


def test_rule_duplicate_teletext_pages_are_refused():
    topics = [{"id": "survival"}, {"id": "fire"}]
    readers = _readers(
        ["survival", "fire"],
        page_map=[
            {"topic": "survival", "page": 300, "colour": 3},
            {"topic": "fire", "page": 300, "colour": 6},
        ],
    )
    with pytest.raises(EditionManifestError, match=r"duplicate teletext page 300"):
        validate_manifest(_manifest(topics=topics, readers=readers))


def test_rule_teletext_page_and_colour_mirror_the_shipped_reader():
    out_of_range = _readers(page_map=[{"topic": "survival", "page": 999, "colour": 3}])
    with pytest.raises(EditionManifestError, match=r"readers\.teletext\.page_map\[0\]\.page"):
        validate_manifest(_manifest(readers=out_of_range))

    bad_colour = _readers(page_map=[{"topic": "survival", "page": 300, "colour": 99}])
    with pytest.raises(EditionManifestError, match=r"readers\.teletext\.page_map\[0\]\.colour"):
        validate_manifest(_manifest(readers=bad_colour))


def test_rule_every_modern_topic_needs_a_teletext_page():
    readers = _readers(["survival", "fire"], page_map=[{"topic": "survival", "page": 300, "colour": 3}])
    with pytest.raises(EditionManifestError, match=r"readers\.teletext\.page_map: 'fire'"):
        validate_manifest(
            _manifest(topics=[{"id": "survival"}, {"id": "fire"}], readers=readers)
        )


def test_rule_every_teletext_page_needs_a_modern_topic():
    topics = [{"id": "survival"}, {"id": "fire"}]
    readers = _readers(
        ["survival"],
        page_map=[
            {"topic": "survival", "page": 300, "colour": 3},
            {"topic": "fire", "page": 400, "colour": 6},
        ],
    )
    with pytest.raises(EditionManifestError, match=r"readers\.modern\.topics: 'fire'"):
        validate_manifest(_manifest(topics=topics, readers=readers))


def test_rule_a_topic_gets_one_teletext_page():
    readers = _readers(
        page_map=[
            {"topic": "survival", "page": 300, "colour": 3},
            {"topic": "survival", "page": 400, "colour": 6},
        ]
    )
    with pytest.raises(EditionManifestError, match=r"duplicate teletext topic 'survival'"):
        validate_manifest(_manifest(readers=readers))
