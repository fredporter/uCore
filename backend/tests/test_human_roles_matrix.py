"""K09 S0: the enforced Wizard/Sorcerer/Knight matrix, pinned row-for-row
against docs/UDOS_DOCUMENTATION.md ("Target role permission matrix")."""

from __future__ import annotations

import pytest

from app.services.human_roles import (
    CAPABILITY_MATRIX,
    canonical_role,
    capabilities_for,
    has_capability,
    publishing_capabilities_for,
    require_capability,
)

# UDOS_DOCUMENTATION.md:30-44 rows, per capability name in human_roles.
EXPECT = {
    "local_ollama": (True, True, True),
    "publish_local": (True, True, True),
    "direct_web_cloud": (False, True, True),
    "cloud_models_agents_apis": (False, True, True),
    "publish_cloud": (False, True, True),
    "direct_google": (False, True, True),
    "submit_canon_proposals": (True, True, True),
    "system_admin": (False, False, True),
    "manage_domains": (False, False, True),
    "curate_canon": (False, False, True),
    "grant_revoke": (False, False, True),
    "read_global_knowledge": (True, True, True),
    "bitchat_local": (True, True, True),
}
ROLES = ("knight", "sorcerer", "wizard")


@pytest.mark.parametrize("capability,expected", EXPECT.items())
def test_matrix_rows(capability, expected):
    for role, want in zip(ROLES, expected, strict=True):
        assert has_capability(role, capability) is want, (role, capability)


def test_unauthenticated_has_no_capabilities():
    for role in ROLES:
        assert capabilities_for(role, authenticated=False).values() == [False] * len(CAPABILITY_MATRIX[role]) or not any(
            capabilities_for(role, authenticated=False).values()
        )


def test_require_capability_denies_knight_cloud():
    with pytest.raises(PermissionError):
        require_capability("knight", "publish_cloud")
    require_capability("wizard", "manage_knowledge_canon")
    require_capability("sorcerer", "publish_cloud")


@pytest.mark.parametrize(
    "raw,canonical,needs",
    [
        ("wizard", "wizard", False),
        ("Wizard", "wizard", False),
        ("sorcerer", "sorcerer", False),
        ("knight", "knight", False),
        ("owner", "wizard", False),
        ("sorceror", "sorcerer", False),
        ("Sorceror", "sorcerer", False),
        ("administrator", "wizard", False),
        ("admin", "wizard", False),
        ("editor", "sorcerer", False),
        ("author", "knight", False),
        ("contributor", "knight", False),
        ("subscriber", "knight", False),
        ("user", "knight", False),
        ("guest", "knight", False),
        ("developer", "knight", False),
        ("crypt", "knight", True),
        ("drone", "knight", True),
        ("tomb", "knight", True),
        ("ghost", "knight", True),
        ("superadmin", "knight", True),
        ("", "knight", True),
    ],
)
def test_crosswalk_table(raw, canonical, needs):
    got, got_needs, _reason = canonical_role(raw)
    assert (got, got_needs) == (canonical, needs)


def test_publishing_subset_matches_matrix():
    for role in ROLES:
        caps = capabilities_for(role)
        pub = publishing_capabilities_for(role, authenticated=True)
        assert set(pub) == {
            "manage_domains",
            "manage_knowledge_canon",
            "manage_applications",
            "publish_cloud",
            "publish_local",
        }
        for name, value in pub.items():
            assert value is caps[name]


def test_unknown_never_grants():
    assert not has_capability("root", "grant_revoke")
    assert not has_capability("root", "publish_cloud")
