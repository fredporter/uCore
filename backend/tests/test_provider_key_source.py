def test_a_provider_key_comes_from_the_store_before_the_environment(monkeypatch):
    """Pinning a key should not require a shell profile, and retiring one should be safe."""
    from app.services import provider_router as router

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-from-env")
    monkeypatch.setattr(router, "_key_from_store", lambda name: "sk-from-store")

    config = router.ProviderConfig.from_yaml("openrouter", {"type": "openrouter"})

    assert config.api_key == "sk-from-store"


def test_the_environment_still_answers_when_the_store_is_empty(monkeypatch):
    from app.services import provider_router as router

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-from-env")
    monkeypatch.setattr(router, "_key_from_store", lambda name: "")

    config = router.ProviderConfig.from_yaml("openrouter", {"type": "openrouter"})

    assert config.api_key == "sk-from-env"


def test_an_explicit_key_still_wins(monkeypatch):
    from app.services import provider_router as router

    monkeypatch.setattr(router, "_key_from_store", lambda name: "sk-from-store")

    config = router.ProviderConfig.from_yaml(
        "openrouter", {"type": "openrouter", "api_key": "sk-explicit"}
    )

    assert config.api_key == "sk-explicit"
