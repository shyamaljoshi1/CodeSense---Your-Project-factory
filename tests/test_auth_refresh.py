"""Token refresh: new valid token, old one revoked (no database: dependencies are overridden)."""
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.auth import routes
from backend.app.auth.deps import get_current_user, get_token_claims
from backend.app.auth.security import decode_token
from backend.app.db import get_db


class FakeDB:
    def __init__(self):
        self.merged = []

    def merge(self, obj):
        self.merged.append(obj)

    def commit(self):
        pass


def test_refresh_issues_new_token_and_revokes_old():
    app = FastAPI()
    app.include_router(routes.router)
    db = FakeDB()
    exp = int((datetime.now(timezone.utc) + timedelta(minutes=3)).timestamp())
    app.dependency_overrides[get_token_claims] = lambda: {"sub": "7", "jti": "old-jti", "exp": exp}
    app.dependency_overrides[get_current_user] = lambda: type("U", (), {"id": 7})()
    app.dependency_overrides[get_db] = lambda: db
    r = TestClient(app).post("/api/auth/refresh")
    assert r.status_code == 200
    claims = decode_token(r.json()["access_token"])
    assert claims["sub"] == "7" and claims["jti"] != "old-jti"
    assert r.json()["expires_in"] > 600
    assert [d.jti for d in db.merged] == ["old-jti"]
