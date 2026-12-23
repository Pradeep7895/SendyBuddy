from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.oauth_relay import app


def test_legacy_callback_preserves_code_and_state(monkeypatch):
    monkeypatch.setattr(settings, "APP_ORIGIN", "http://localhost:5173")
    with TestClient(app, base_url="http://localhost:8080") as client:
        response = client.get("/", params={"code": "test-code", "state": "test-state"}, follow_redirects=False)
        assert response.status_code == 303
        target = urlparse(response.headers["location"])
        assert (target.netloc, target.path) == ("localhost:5173", "/auth/callback")
        assert parse_qs(target.query) == {"code": ["test-code"], "state": ["test-state"]}
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert client.get("/", params={"code": "test-code"}).status_code == 422
        assert client.get("/", params={"state": "test-state"}).status_code == 400
        assert client.get("/", params={"code": "test-code", "state": "test-state"}, headers={"Host": "untrusted.invalid"}).status_code == 403
