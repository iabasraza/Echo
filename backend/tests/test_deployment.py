"""Single-workspace deployment checks using disposable, fictional data."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.maintenance import backup_database
from test_reply_examples import Model, send
from test_retrieval import FakeEmbeddings, build, ingest, profile, search, semantic_client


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
    provider = Model()
    with TestClient(create_app(tmp_path / "test.db", api_token="", llm_provider=provider)) as client:
        pid = profile(client)
        for _ in range(60):
            send(client, pid).raise_for_status()
        now += 15
        response = send(client, profile(client))
        assert response.status_code == 429 and response.headers["Retry-After"] == "45"
        assert len(provider.plans) == 60
        assert client.get("/health").is_success
        now += 45
        send(client, pid).raise_for_status()


def test_cancel_and_resume_bounded_jobs(semantic_client, monkeypatch):
    client, embedder = semantic_client
    first, second, third = [profile(client) for _ in range(3)]
    for pid in (first, second, third):
        ingest(client, pid, "Pasta night")
    build(client, first).raise_for_status()
    ingest(client, first, "New lesson", day=15)
    retrieval = client.app.state.retrieval
    original = [c.name for c in retrieval.client.list_collections()]
    client.app.state.preparation.capacity = 2
    retrieval.batch_size = 1
    entered, release = Event(), Event()
    embed = embedder.embed

    def pause(texts):
        entered.set()
        assert release.wait(10)
        return embed(texts)

    monkeypatch.setattr(embedder, "embed", pause)
    active, queued, blocked = [f"/profiles/{pid}/preparation" for pid in (first, second, third)]
    with ThreadPoolExecutor() as pool:
        running = pool.submit(client.post, active)
        try:
            assert entered.wait(5)
            waiting = pool.submit(client.post, queued)
            # The second request waits on the same file lock as the first.
            deadline = monotonic() + 5
            while client.get(queued).json()["state"] != "running":
                assert monotonic() < deadline
                sleep(0.01)
            assert client.post(active).status_code == 202
            assert client.post(blocked).status_code == 429
            client.delete(queued).raise_for_status()
            waiting.result(timeout=3).raise_for_status()
            assert client.get(queued).json()["state"] == "pending"
            client.delete(active).raise_for_status()
        finally:
            release.set()
        running.result().raise_for_status()
    assert client.get(active).json()["state"] == "pending"
    assert [c.name for c in retrieval.client.list_collections()] == original
    client.post(active).raise_for_status()
    assert client.get(active).json()["state"] == "ready"
    assert client.get(f"/profiles/{first}/messages").json()["total"] == 2


def test_restore_rebuild_and_delete_exclude_temporary_chat(tmp_path, capsys):
    live = tmp_path / "live" / "echo.db"
    token = "fictional-secret"
    marker = "tempuser782"
    reply = "tempreply965"
    provider = Model()
    provider.social_answer = "Saved response."

    def open_workspace(path):
        return TestClient(create_app(path, embedder=FakeEmbeddings(), llm_provider=provider, api_token=token),
                          headers={"Authorization": "Bearer " + token})

    with open_workspace(live) as client:
        pid, other = profile(client), profile(client)
        ingest(client, pid, "Pasta night")
        ingest(client, other, "Python lesson")
        url = f"/profiles/{pid}"
        sid = client.post(url + "/sessions", json={}).raise_for_status().json()["id"]
        send(client, pid, "saved message", session_id=sid, session_revision=0).raise_for_status()
        provider.social_answer = "A short " + reply
        assert reply in send(client, pid, marker, temporary_context={}).raise_for_status().json()["answer"]
        client.post(url + "/preparation").raise_for_status()
        backup = backup_database(live, tmp_path / "backup.db")
    logs = capsys.readouterr()
    events = [json.loads(line) for line in logs.out.splitlines() if line.startswith("{")]
    assert any(event.get("provider_calls") == 3 for event in events)
    assert any(event.get("embedded_texts") == 1 and event.get("preparation_result") == "published"
               for event in events)
    for private in (token, marker, reply):
        assert private not in logs.out + logs.err
    assert all(text.encode() not in backup.read_bytes() for text in (marker, reply))
    restored = backup_database(backup, tmp_path / "restored" / "echo.db")
    with sqlite3.connect(restored) as db:
        assert db.execute("pragma integrity_check").fetchall() == [("ok",)]
        assert not db.execute("pragma foreign_key_check").fetchall()
    with open_workspace(restored) as client:
        assert client.get(url + f"/sessions/{sid}/turns").json()["total"] == 2
        for owner in (pid, other):
            build(client, owner).raise_for_status()
        assert "Pasta night" in search(client, pid).text
        assert "Pasta night" not in search(client, other).text
        for collection in client.app.state.retrieval.client.list_collections():
            docs = collection.get()["documents"]
            assert all(text not in str(docs) for text in (marker, reply))
        client.delete(url).raise_for_status()
        assert client.get(url + "/messages").status_code == 404
        assert "Python lesson" in search(client, other, "Python").text
