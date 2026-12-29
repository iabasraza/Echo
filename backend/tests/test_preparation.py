"""Browser setup can reconnect and safely repeat a background preparation request."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

from fastapi.testclient import TestClient

from app.llm import LLMSettings, OpenAIProvider
from app.main import create_app
from test_retrieval import FakeEmbeddings, ingest, profile, search, semantic_client


def test_restart_reuses_snapshot_and_preserves_unprepared_import(tmp_path):
    embedder = FakeEmbeddings()
    path = tmp_path / "setup.db"

    def app():
        return create_app(path, embedder=embedder, llm_provider=OpenAIProvider(LLMSettings()), api_token="")

    with TestClient(app()) as c:
        pid = profile(c)
        url = f"/profiles/{pid}/preparation"
        assert c.get(url).json()["state"] == "empty"
        assert c.post(url).json()["state"] == "empty"
        assert not c.get(url).json()["model_configured"]
        assert c.post("/profiles/missing/preparation").status_code == 404
        ingest(c, pid, "Pasta night")
    with TestClient(app()) as c:
        assert c.get(url).json()["state"] == "pending"
        assert c.post(url).status_code == 202
        assert c.get(url).json()["state"] == "ready"
    with TestClient(app()) as c:
        assert c.post(url).json()["state"] == "ready"
        assert len(embedder.calls) == 1
        assert search(c, pid).json()["items"]
        assert len(c.get(f"/profiles/{pid}/conversations").json()) == 1
        ingest(c, pid, "Python lesson")
        assert c.get(url).json()["state"] == "pending"
        embedder.fail = True
        c.post(url).raise_for_status()
        assert c.get(url).json()["state"] == "failed"
        assert c.get(f"/profiles/{pid}/messages").json()["total"] == 2
        embedder.fail = False
        c.post(url).raise_for_status()
        assert c.get(url).json()["state"] == "ready"
        assert search(c, pid, "Python").json()["items"]


def test_setup_tracks_real_progress_without_blocking_speaker_review(semantic_client, monkeypatch):
    c, embedder = semantic_client
    pid, other = profile(c), profile(c)
    url = f"/profiles/{pid}/preparation"
    cid = ingest(c, pid, "Pasta?\n14/10/2026, 09:01 - Sara: Yes!")
    ingest(c, pid, "Second exchange", day=15)
    c.app.state.retrieval.batch_size = 1
    embed = embedder.embed
    entered, release = Event(), Event()

    def pause(texts):
        if embedder.calls:
            entered.set()
            assert release.wait(10)
        return embed(texts)

    monkeypatch.setattr(embedder, "embed", pause)
    with ThreadPoolExecutor() as pool:
        task = pool.submit(c.post, url)
        try:
            assert entered.wait(10)
            state = c.get(url).json()
            assert state["state"] == "running" and state["completed"] == 1 and state["total"] == 2
            assert c.post(url).json() == state
            assert c.get(f"/profiles/{other}/preparation").json()["state"] == "empty"
            persona = f"/profiles/{pid}/persona"
            pair = {"conversation_id": cid, "user_speaker": "Ali", "target_speaker": "Sara"}
            draft = c.post(persona + "/preview", json=pair).raise_for_status().json()
            c.put(persona, json={**pair, "enabled": True, "revision": 0, "habits": draft["suggestions"]}).raise_for_status()
            assert c.get(url).json()["target_speaker"] == "Sara"
            assert c.get(f"/profiles/{other}/preparation").json()["target_speaker"] is None
        finally:
            release.set()
        assert task.result().status_code == 202
    assert c.get(url).json()["state"] == "ready"
    assert len(embedder.calls) == 2


def test_concurrent_import_rejects_stale_preparation(semantic_client, monkeypatch):
    c, embedder = semantic_client
    pid = profile(c)
    url = f"/profiles/{pid}/preparation"
    ingest(c, pid, "First")
    embed = embedder.embed

    def change(texts):
        ingest(c, pid, "Second")
        return embed(texts)

    monkeypatch.setattr(embedder, "embed", change)
    c.post(url).raise_for_status()
    assert c.get(url).json()["state"] == "failed"
    assert search(c, pid).status_code == 409
    monkeypatch.setattr(embedder, "embed", embed)
    c.post(url).raise_for_status()
    assert c.get(url).json()["state"] == "ready"
    assert c.get(f"/profiles/{pid}/messages").json()["total"] == 2


def test_setup_only_exposes_configuration_flag(tmp_path):
    provider = OpenAIProvider(LLMSettings(api_key="fictional-secret", model="fictional-model"))
    with TestClient(create_app(tmp_path / "configured.db", llm_provider=provider, api_token="")) as c:
        response = c.get(f"/profiles/{profile(c)}/preparation")
        assert response.json()["model_configured"] is True
        assert "fictional" not in response.text
