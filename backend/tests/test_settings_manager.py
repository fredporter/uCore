from pathlib import Path

from app.core.settings import Settings
from app.services.settings_manager import SettingsManager


def test_settings_manager_defaults(tmp_path: Path):
    target = tmp_path / "system_settings.json"
    mgr = SettingsManager(target)
    all_data = mgr.get_all()
    assert all_data["global"]["theme"] == "dark"
    assert all_data["user"]["displayName"] == "uDos Developer"
    assert target.exists()


def test_settings_manager_update_scope(tmp_path: Path):
    target = tmp_path / "system_settings.json"
    mgr = SettingsManager(target)
    updated = mgr.update_scope("global", {"theme": "light", "fontSize": 18})
    assert updated["global"]["theme"] == "light"
    assert updated["global"]["fontSize"] == 18

    # Reload from disk
    mgr2 = SettingsManager(target)
    assert mgr2.get_scope("global")["theme"] == "light"


def test_settings_manager_profile_isolation(tmp_path: Path):
    target = tmp_path / "system_settings.json"
    mgr = SettingsManager(target)

    # Set preferences for default profile
    mgr.update_user_preferences({"themeMode": "dark", "fontSize": 14}, profile_id="default")

    # Set preferences for Alice profile
    mgr.update_user_preferences({"themeMode": "light", "fontSize": 20}, profile_id="alice")

    default_prefs = mgr.get_user_preferences(profile_id="default")
    alice_prefs = mgr.get_user_preferences(profile_id="alice")

    assert default_prefs["themeMode"] == "dark"
    assert default_prefs["fontSize"] == 14
    assert alice_prefs["themeMode"] == "light"
    assert alice_prefs["fontSize"] == 20

    # User settings scope also reflects profile
    mgr.update_scope("user", {"displayName": "Alice Smith"}, profile_id="alice")
    alice_user = mgr.get_scope("user", profile_id="alice")
    default_user = mgr.get_scope("user", profile_id="default")

    assert alice_user["displayName"] == "Alice Smith"
    assert default_user["displayName"] == "uDos Developer"


def test_advanced_display_preference_persists_per_profile(tmp_path: Path):
    target = tmp_path / "system_settings.json"
    mgr = SettingsManager(target)
    assert not mgr.get_user_preferences(profile_id="default").get("advancedView", False)
    mgr.update_user_preferences({"advancedView": True}, profile_id="alice")
    reloaded = SettingsManager(target)
    assert reloaded.get_user_preferences(profile_id="alice")["advancedView"] is True
    assert not reloaded.get_user_preferences(profile_id="default").get("advancedView", False)
    reloaded.update_user_preferences({"advancedView": False}, profile_id="alice")
    assert SettingsManager(target).get_user_preferences(profile_id="alice")["advancedView"] is False


def test_reading_font_roundtrip_is_profile_owned(tmp_path: Path):
    manager = SettingsManager(tmp_path / "settings.json")
    manager.update_user_preferences({"readingFont": "sans"}, profile_id="alice")
    restored = SettingsManager(tmp_path / "settings.json")
    assert restored.get_user_preferences(profile_id="alice")["readingFont"] == "sans"
    assert restored.get_user_preferences(profile_id="bob").get("readingFont") != "sans"


def test_runtime_context_uses_existing_identity_and_configured_roots(
    monkeypatch,
    tmp_path: Path,
):
    from app.services import identity

    config = Settings(
        vault_root=tmp_path / "Vault",
        shared_vault_root=tmp_path / "Shared",
        public_vault_root=tmp_path / "Public",
    )
    monkeypatch.setattr(
        identity,
        "peek_identity_metadata",
        lambda: {
            "install_id": "install-123",
            "active_profile_id": "profile-alice",
        },
    )

    assert config.runtime_context() == {
        "installation_uid": "install-123",
        "user_profile_uid": "profile-alice",
        "vault_paths": {
            "user": str(tmp_path / "Vault"),
            "shared": str(tmp_path / "Shared"),
            "public": str(tmp_path / "Public"),
        },
    }


def test_settings_resolve_vault_roots_from_environment_then_persisted(monkeypatch, tmp_path):
    import app.core.settings as settings_module

    runtime = tmp_path / "runtime"
    (runtime / "data").mkdir(parents=True)
    (runtime / "data" / "vault_paths.json").write_text(
        '{"user": "/persisted/User", "shared": "/persisted/Shared", "public": "/persisted/Public"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "_UDOS_HOME", runtime)
    monkeypatch.setenv("UDOS_VAULT_ROOT", str(tmp_path / "Environment"))

    config = Settings()

    assert config.vault_root == tmp_path / "Environment"
    assert config.shared_vault_root == Path("/persisted/Shared")
    assert config.public_vault_root == Path("/persisted/Public")


def test_settings_ignore_invalid_persisted_vault_roots(monkeypatch, tmp_path):
    import app.core.settings as settings_module

    runtime = tmp_path / "runtime"
    (runtime / "data").mkdir(parents=True)
    (runtime / "data" / "vault_paths.json").write_text("{", encoding="utf-8")
    monkeypatch.setattr(settings_module, "_UDOS_HOME", runtime)
    monkeypatch.delenv("UDOS_VAULT_ROOT", raising=False)
    monkeypatch.delenv("UDOS_USER_VAULT_ROOT", raising=False)

    assert Settings().vault_root == Path.home() / "Documents" / "Vault"


def test_settings_reject_overlapping_or_relative_environment_roots(monkeypatch, tmp_path):
    monkeypatch.setenv("UDOS_VAULT_ROOT", str(tmp_path / "Vault"))
    monkeypatch.setenv("UDOS_SHARED_ROOT", str(tmp_path / "Vault" / "Shared"))
    monkeypatch.setenv("UDOS_PUBLIC_ROOT", str(tmp_path / "Public"))

    try:
        Settings()
    except ValueError as exc:
        assert "must not overlap" in str(exc)
    else:
        raise AssertionError("Overlapping vault roots unexpectedly passed validation")

    monkeypatch.setenv("UDOS_VAULT_ROOT", "relative/Vault")
    monkeypatch.setenv("UDOS_SHARED_ROOT", str(tmp_path / "Shared"))
    try:
        Settings()
    except ValueError as exc:
        assert "absolute path" in str(exc)
    else:
        raise AssertionError("Relative vault root unexpectedly passed validation")

    monkeypatch.setenv("UDOS_VAULT_ROOT", str(tmp_path / "Vault"))
    monkeypatch.setenv("UDOS_SHARED_ROOT", str(tmp_path / "vault"))
    monkeypatch.setenv("UDOS_PUBLIC_ROOT", str(tmp_path / "Public"))
    try:
        Settings()
    except ValueError as exc:
        assert "must not overlap" in str(exc)
    else:
        raise AssertionError("Case-equivalent vault roots unexpectedly passed validation")


def test_personal_vault_aliases_share_one_precedence(monkeypatch, tmp_path):
    monkeypatch.setenv("UDOS_VAULT_ROOT", str(tmp_path / "Primary"))
    monkeypatch.setenv("UDOS_USER_VAULT_ROOT", str(tmp_path / "Legacy"))

    from app.knowledge.config import user_vault_root

    assert Settings().vault_root == tmp_path / "Primary"
    assert user_vault_root() == tmp_path / "Primary"


def test_runtime_context_does_not_mint_identity(monkeypatch, tmp_path):
    from app.services import identity

    target = tmp_path / "identity.json"
    monkeypatch.setattr(identity, "_identity_file", lambda: target)

    context = Settings().runtime_context()

    assert context["installation_uid"] == ""
    assert not target.exists()
