"""Single-workspace deployment checks using disposable, fictional data."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.maintenance import backup_database
from test_chat import Embeddings, Model, send, start


def test_https_requires_authentication_and_rejects_untrusted_forwarding(tmp_path, monkeypatch):
    monkeypatch.setenv("ECHO_REQUIRE_HTTPS", "1")
    with pytest.raises(ValueError, match="ECHO_API_TOKEN"):
        create_app(tmp_path / "test.db", api_token="")
    app = create_app(tmp_path / "test.db", api_token="test-secret")
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("http://testserver/profiles", headers={"X-Forwarded-Proto": "https"}).status_code == 403
        assert client.get("/health").is_success
        assert client.get("/profiles").status_code == 401
        client.headers["Authorization"] = "Bearer test-secret"
        assert client.get("/profiles").is_success


def test_rate_limited_before_model_or_embedding_work(tmp_path, monkeypatch):
    now = 100
    monkeypatch.setattr("app.security.monotonic", lambda: now)
    model = Model()
    with TestClient(create_app(tmp_path / "test.db", api_token="", embedder=Embeddings(), llm_provider=model)) as client:
        base, sid = start(client)
        for revision in range(60):
            send(client, base, sid, "hey", revision).raise_for_status()
        now += 15
        response = send(client, base, sid, "hey", 60)
        assert response.status_code == 429 and response.headers["Retry-After"] == "45"
        assert len(model.calls) == 60
        now += 45
        send(client, base, sid, "hey", 60).raise_for_status()


def test_restored_backup_works_and_logs_stay_private(tmp_path, capsys):
    live, token, model = tmp_path / "live/echo.db", "fictional-secret", Model()
    model.answer = "private-reply-965"

    def workspace(path):
        return TestClient(create_app(path, embedder=Embeddings(), llm_provider=model, api_token=token),
                          headers={"Authorization": "Bearer " + token})

    with workspace(live) as client:
        base, sid = start(client)
        send(client, base, sid, "private-message-782").raise_for_status()
        backup = backup_database(live, tmp_path / "backup.db")
    logs = capsys.readouterr()
    events = [json.loads(line) for line in logs.out.splitlines() if line.startswith("{")]
    assert any(event.get("provider_calls") == 1 for event in events)
    assert any(event.get("preparation_result") == "published" for event in events)
    for private in (token, "private-message-782", "private-reply-965", "interview"):
        assert private not in logs.out + logs.err
    restored = backup_database(backup, tmp_path / "restored/echo.db")
    with sqlite3.connect(restored) as db:
        assert db.execute("pragma integrity_check").fetchall() == [("ok",)]
    with workspace(restored) as client:
        assert client.get(f"{base}/sessions/{sid}/turns").json()["total"] == 2
        client.post(base + "/preparation").raise_for_status()
        send(client, base, sid, "hey", 1).raise_for_status()
