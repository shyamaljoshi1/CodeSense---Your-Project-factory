"""BYOT: encrypted per-user Gemini keys, per-request config, settings API (no database, no network)."""
import contextvars
import threading

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.agent import byot, llm
from backend.app.agent.byot import LLMConfig, LLMKeyMissing, bind_iter, current, use_llm

KEY = "AIzaSyTestKey_abcdefghijklmnopqrstuvwx9F2"
CFG = LLMConfig(api_key=KEY, model="gemini-main", fast_model="gemini-fast", vision_model="gemini-main", user_id=1)


def test_encrypt_roundtrip_and_mask():
    token = byot.encrypt_key(KEY)
    assert KEY not in token and byot.decrypt_key(token) == KEY
    assert byot.decrypt_key("not-a-token") is None
    assert byot.mask(KEY) == "x9F2" and KEY not in repr(CFG)


def test_current_requires_a_key():
    with pytest.raises(LLMKeyMissing):
        current()
    with use_llm(CFG):
        assert current().api_key == KEY
    with pytest.raises(LLMKeyMissing):
        current()


def test_bind_iter_survives_fresh_contexts_per_step():
    """Starlette advances streaming generators in worker threads with fresh context copies."""
    def gen():
        for _ in range(3):
            yield current().model

    it = bind_iter(gen(), CFG)
    seen = []
    for _ in range(3):
        ctx = contextvars.Context()              # empty context, like a new worker thread
        t = threading.Thread(target=lambda: seen.append(ctx.run(next, it)))
        t.start(); t.join()
    assert seen == ["gemini-main"] * 3


def test_chat_uses_the_active_users_key_and_models(monkeypatch):
    calls = []

    class FakeCompletions:
        def create(self, **kw):
            calls.append(kw["model"])
            msg = type("M", (), {"content": "ok"})()
            return type("R", (), {"choices": [type("C", (), {"message": msg})()]})()

    def fake_client(api_key, timeout):
        calls.append(api_key)
        return type("Client", (), {"chat": type("Chat", (), {"completions": FakeCompletions()})()})()

    monkeypatch.setattr(llm, "_client_for", fake_client)
    with use_llm(CFG):
        assert llm.chat([{"role": "user", "content": "x"}]) == "ok"
        llm.chat([{"role": "user", "content": "x"}], fast=True)
    assert calls == [KEY, "gemini-main", KEY, "gemini-fast"]


def test_model_filtering_and_defaults():
    ids = ["models/gemini-3-flash-preview", "gemini-flash-lite-latest", "gemini-2.5-flash-preview-tts",
           "gemini-embedding-001", "gemini-3-pro-image", "imagen-4"]
    models = byot.chat_models(ids)
    assert models == ["gemini-3-flash-preview", "gemini-flash-lite-latest"]
    main = byot.default_model(models)
    assert main == "gemini-3-flash-preview" and byot.default_fast_model(models, main) == "gemini-flash-lite-latest"


class FakeDB:
    def __init__(self):
        self.rows = {}

    def get(self, model, pk):
        return self.rows.get(pk)

    def add(self, row):
        self.rows[row.user_id] = row

    def delete(self, row):
        self.rows.pop(row.user_id, None)

    def commit(self):
        pass


def test_settings_api_never_returns_the_key(monkeypatch):
    from backend.app.api import settings as settings_api
    from backend.app.auth.deps import get_current_user
    from backend.app.db import get_db

    monkeypatch.setattr(settings_api, "verify_key", lambda key, model=None: (["gemini-a", "gemini-b"], model or "gemini-a"))
    app = FastAPI()
    app.include_router(settings_api.router)
    db = FakeDB()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: type("U", (), {"id": 7})()
    c = TestClient(app)

    assert c.get("/api/settings/llm").json()["configured"] is False
    assert c.put("/api/settings/llm", json={"api_key": "short"}).status_code == 422
    r = c.put("/api/settings/llm", json={"api_key": KEY})
    assert r.status_code == 200 and KEY not in r.text
    body = r.json()
    assert body["configured"] and body["key_hint"] == "x9F2" and body["model"] == "gemini-a"
    assert body["models"] == ["gemini-a", "gemini-b"]
    assert KEY not in db.rows[7].key_encrypted and byot.decrypt_key(db.rows[7].key_encrypted) == KEY

    r = c.put("/api/settings/llm", json={"model": "gemini-b"})        # change model, keep the saved key
    assert r.json()["model"] == "gemini-b" and r.json()["key_hint"] == "x9F2"
    assert c.delete("/api/settings/llm").status_code == 204
    assert c.get("/api/settings/llm").json()["configured"] is False


def test_require_llm_maps_to_428(monkeypatch):
    from backend.app.main import app as real_app
    from backend.app.auth.deps import get_current_user
    from backend.app.db import get_db

    monkeypatch.setattr("backend.app.auth.deps.llm_config_for", lambda db, uid: None)
    real_app.dependency_overrides[get_db] = lambda: FakeDB()
    real_app.dependency_overrides[get_current_user] = lambda: type("U", (), {"id": 7})()
    try:
        r = TestClient(real_app).post("/api/generate-tests", json={"repo_id": "x" * 36, "target": "a.py:f"})
    finally:
        real_app.dependency_overrides.clear()
    assert r.status_code == 428 and r.json()["code"] == "llm_key_missing"
