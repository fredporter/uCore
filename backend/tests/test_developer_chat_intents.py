from app.api import developer_api


def test_developer_chat_intent_dispatch_is_retired():
    assert not hasattr(developer_api, "_execute_developer_read_intent")
