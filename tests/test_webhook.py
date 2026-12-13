from __future__ import annotations

from typing import Any

import pytest

from omniclip import db, webhook


class FakeCache:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.store.get(key)

    def set(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        self.store[key] = str(value)

    def get_json(self, key: str) -> Any:
        import json

        raw = self.store.get(key)
        return json.loads(raw) if raw else None

    def put_json(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        import json

        self.store[key] = json.dumps(value, ensure_ascii=False)

    def forget(self, key: str) -> None:
        self.store.pop(key, None)

    def exists(self, key: str) -> bool:
        return key in self.store


@pytest.fixture()
def env(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        webhook,
        "settings",
        SimpleNamespace(
            telegram=SimpleNamespace(
                bot_token="",
                chat_id=None,
                webhook_secret="",
                allowed_chat_ids="",
                delete_local_after_upload=True,
                max_upload_bytes=50 * 1024 * 1024,
            )
        ),
    )
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.sqlite3")
    db.init_db()

    fake_cache = FakeCache()
    for name in ("get", "set", "get_json", "put_json", "forget", "exists"):
        monkeypatch.setattr(webhook.cache, name, getattr(fake_cache, name))

    sent: list[tuple[str, str]] = []
    queue: list[tuple[str, dict]] = []

    monkeypatch.setattr(webhook.telegram, "send_message", lambda text, chat_id=None, reply_markup=None, parse_mode=None: sent.append((str(chat_id), text)) or True)
    monkeypatch.setattr(webhook.telegram, "answer_callback_query", lambda callback_id, text=None: True)
    monkeypatch.setattr(webhook.telegram, "set_chat_id", lambda chat_id: None)
    monkeypatch.setattr(webhook.telegram, "get_chat_id", lambda: None)

    class FakeQueue:
        def enqueue(self, name: str, **kwargs: Any) -> bool:
            queue.append((name, kwargs))
            return True

    return {"sent": sent, "queue": queue, "q": FakeQueue(), "cache": fake_cache}


def test_verify_secret(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(webhook, "settings", SimpleNamespace(telegram=SimpleNamespace(webhook_secret="rahasia")))
    assert webhook.verify_secret("rahasia") is True
    assert webhook.verify_secret("salah") is False
    assert webhook.verify_secret(None) is False
    monkeypatch.setattr(webhook, "settings", SimpleNamespace(telegram=SimpleNamespace(webhook_secret="")))
    assert webhook.verify_secret("") is False


def test_help_and_unknown_command(env):
    update = {"update_id": 1, "message": {"chat": {"id": 42}, "text": "/start"}}
    assert webhook.handle_update(update, env["q"])["handled"] is True
    assert "OmniClip" in env["sent"][-1][1]

    webhook.handle_update({"update_id": 2, "message": {"chat": {"id": 42}, "text": "/ngawur"}}, env["q"])
    assert "tidak dikenal" in env["sent"][-1][1]


def test_campaign_flow_collects_video_then_brief(env):
    chat = {"id": 42}
    webhook.handle_message({"chat": chat, "text": "/campaign"}, env["q"])
    assert "Campaign mode" in env["sent"][-1][1]

    webhook.handle_message({"chat": chat, "text": "https://youtu.be/dQw4w9WgXcQ"}, env["q"])
    assert "Video diterima" in env["sent"][-1][1]

    webhook.handle_message({"chat": chat, "text": "Buat klip lucu maksimal 30 detik"}, env["q"])
    assert env["queue"], "analysis job must be queued"
    name, kwargs = env["queue"][-1]
    assert name == "analyze"
    assert kwargs["campaign_brief"] == "Buat klip lucu maksimal 30 detik"
    assert kwargs["campaign_id"] >= 1
    assert "dQw4w9WgXcQ" in kwargs["video_url"]

    campaign = db.get_campaign(kwargs["campaign_id"])
    assert campaign is not None
    assert campaign["brief_text"] == "Buat klip lucu maksimal 30 detik"


def test_campaign_inline_syntax_with_options(env):
    chat = {"id": 42}
    text = "/campaign https://youtu.be/dQw4w9WgXcQ | Brief singkat | klip=2; min=20; max=40; rasio=1:1; bahasa=en"
    webhook.handle_message({"chat": chat, "text": text}, env["q"])
    assert env["queue"], "analysis job must be queued"
    rules = env["queue"][-1][1]["campaign_rules"]
    assert rules["clip_count"] == 2
    assert rules["min_duration"] == 20
    assert rules["max_duration"] == 40
    assert rules["aspect_ratio"] == "1:1"
    assert rules["subtitle_language"] == "en"


def test_cancel_resets_state(env):
    chat_id = "42"
    webhook.put_state(chat_id, {"step": "video"})
    webhook.handle_message({"chat": {"id": 42}, "text": "/cancel"}, env["q"])
    assert webhook.cache.get_json(webhook.state_key(chat_id)) is None


def test_render_callback_marks_job_and_queues(env):
    job = db.create_video_job(video_url="https://youtu.be/dQw4w9WgXcQ", title="Klip", status="waiting_approval")
    update = {
        "update_id": 10,
        "callback_query": {
            "id": "cb1",
            "data": f"render_{job['id']}_en",
            "message": {"chat": {"id": 42}},
        },
    }
    assert webhook.handle_update(update, env["q"])["handled"] is True
    assert env["queue"][-1] == ("render", {"job_id": job["id"], "chat_id": "42"})
    stored = db.get_video_job(job["id"])
    assert stored is not None
    assert stored["status"] == "processing"
    assert stored["subtitle_language"] == "en"


def test_render_command_with_language(env):
    job = db.create_video_job(video_url="https://youtu.be/dQw4w9WgXcQ", title="Klip", status="waiting_approval")
    webhook.handle_message({"chat": {"id": 42}, "text": f"/render {job['id']} id"}, env["q"])
    assert env["queue"][-1] == ("render", {"job_id": job["id"], "chat_id": "42"})
    assert db.get_video_job(job["id"])["subtitle_language"] == "id"


def test_duplicate_update_is_ignored(env):
    update = {"update_id": 77, "message": {"chat": {"id": 42}, "text": "/status"}}
    webhook.handle_update(update, env["q"])
    first = len(env["sent"])
    assert webhook.handle_update(update, env["q"])["duplicate"] is True
    assert len(env["sent"]) == first


def test_unhandled_update_is_forwarded_to_n8n(env, monkeypatch):
    forwarded: list[dict] = []
    monkeypatch.setattr(webhook.n8n_forward, "is_configured", lambda: True)
    monkeypatch.setattr(webhook, "forwardable_to_n8n", lambda update: True)
    monkeypatch.setattr(webhook.n8n_forward, "forward_update", lambda update: forwarded.append(update) or True)

    update = {
        "update_id": 901,
        "message": {"chat": {"id": 42}, "text": "https://www.youtube.com/watch?v=iG9CE55wbtY"},
    }
    result = webhook.handle_update(update, env["q"])

    assert result["handled"] is False
    assert forwarded == [update]
    assert env["queue"] == []


def test_analysis_enqueue_skipped_when_n8n_handles_the_link(env, monkeypatch):
    monkeypatch.setattr(webhook.n8n_forward, "is_configured", lambda: True)
    monkeypatch.setattr(webhook, "forwardable_to_n8n", lambda update: True)
    monkeypatch.setattr(webhook.n8n_forward, "forward_update", lambda update: True)

    update = {"update_id": 905, "message": {"chat": {"id": 42}, "text": "https://youtu.be/iG9CE55wbtY"}}
    webhook.handle_update(update, env["q"])

    assert env["queue"] == []


def test_handled_update_is_not_forwarded(env, monkeypatch):
    forwarded: list[dict] = []
    monkeypatch.setattr(webhook.n8n_forward, "is_configured", lambda: True)
    monkeypatch.setattr(webhook, "forwardable_to_n8n", lambda update: True)
    monkeypatch.setattr(webhook.n8n_forward, "forward_update", lambda update: forwarded.append(update) or True)

    result = webhook.handle_update({"update_id": 902, "message": {"chat": {"id": 42}, "text": "/status"}}, env["q"])

    assert result["handled"] is True
    assert forwarded == []


def test_forward_respects_chat_allowlist(env, monkeypatch):
    from types import SimpleNamespace

    allowed = SimpleNamespace(n8n_forward_chat_ids="42, 99")

    def call(update):
        monkeypatch.setattr(webhook, "settings", allowed)
        return webhook.forwardable_to_n8n(update)

    assert call({"message": {"chat": {"id": 42}}}) is True
    assert call({"message": {"chat": {"id": 99}}}) is True
    assert call({"message": {"chat": {"id": 7}}}) is False
    assert call({"edited_message": {"chat": {"id": 42}}}) is False

    monkeypatch.setattr(webhook, "settings", SimpleNamespace(n8n_forward_chat_ids=""))
    assert webhook.forwardable_to_n8n({"message": {"chat": {"id": 7}}}) is True


def test_trend_hunt_survives_a_dead_n8n(env, monkeypatch):
    monkeypatch.setattr(webhook.n8n_forward, "is_configured", lambda: True)
    monkeypatch.setattr(webhook, "forwardable_to_n8n", lambda update: True)
    monkeypatch.setattr(webhook.n8n_forward, "forward_update", lambda update: False)

    update = {"update_id": 903, "message": {"chat": {"id": 42}, "text": "trend gaming"}}
    result = webhook.handle_update(update, env["q"])

    assert result["handled"] is True
    assert ("hunt", {"keyword": "gaming"}) in [(name, {"keyword": kw.get("keyword")}) for name, kw in env["queue"]]


def test_dead_n8n_does_not_swallow_a_youtube_link(env, monkeypatch):
    monkeypatch.setattr(webhook.n8n_forward, "is_configured", lambda: True)
    monkeypatch.setattr(webhook, "forwardable_to_n8n", lambda update: True)
    monkeypatch.setattr(webhook.n8n_forward, "forward_update", lambda update: False)

    update = {"update_id": 904, "message": {"chat": {"id": 42}, "text": "https://www.youtube.com/watch?v=iG9CE55wbtY"}}
    result = webhook.handle_update(update, env["q"])

    assert result["handled"] is False
    assert env["queue"] == []


def test_youtube_link_is_analysed_locally_when_n8n_is_not_configured(env, monkeypatch):
    monkeypatch.setattr(webhook.n8n_forward, "is_configured", lambda: False)

    update = {"update_id": 906, "message": {"chat": {"id": 42}, "text": "https://www.youtube.com/watch?v=iG9CE55wbtY"}}
    result = webhook.handle_update(update, env["q"])

    assert result["handled"] is True
    assert [name for name, _ in env["queue"]] == ["analyze"]


def test_parse_options_aliases():
    options = webhook.parse_options("jumlah=4; min=12; max=33; larangan=judi, rokok; wajib=logo")
    assert options["clip_count"] == 4
    assert options["min_duration"] == 12
    assert options["max_duration"] == 33
    assert options["banned_words"] == "judi, rokok"
    rules = webhook.build_rules(options)
    assert rules["banned_words"] == ["judi", "rokok"]
    assert rules["required_elements"] == ["logo"]
