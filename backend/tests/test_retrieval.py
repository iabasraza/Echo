import math
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import ChunkTerm, Message
from app.main import create_app
from app.retrieval import IndexRequired, LocalEmbeddings, RetrievalUnavailable, make_chunks, usable


class FakeEmbeddings:
    """Deterministic vectors test plumbing, not the real model's language ability."""

    model = "test/topics-v1"

    def __init__(self):
        self.fail = False
        self.calls = []

    def embed(self, texts):
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError("Simulated embedding failure")
        return [[1.0, 0.0, 0.0] if any(word in text.lower() for word in ("pasta", "meal", "restaurant"))
                else [0.0, 1.0, 0.0] if "python" in text.lower()
                else [0.0, 0.0, 1.0] for text in texts]


@pytest.fixture
def semantic_client(tmp_path):
    embedder = FakeEmbeddings()
    with TestClient(create_app(tmp_path / "echo.db", embedder=embedder)) as client:
        yield client, embedder


def profile(client):
    return client.post("/profiles", json={"name": "Semantic sample"}).json()["id"]


def ingest(client, pid, text, day=14):
    result = client.post(f"/profiles/{pid}/imports", json={
        "title": "Fictional sample", "date_order": "day-first",
        "transcript": f"{day}/10/2026, 09:00 - Ali: {text}",
    })
    assert result.status_code == 201, result.text
    return result.json()["id"]


def build(client, pid):
    return client.app.state.retrieval.build(pid)


def search(client, pid, cid, query="meal", limit=5):
    """Resolve the ranked message IDs to their text."""
    hits = client.app.state.retrieval.search(pid, cid, [query], limit)
    with client.app.state.database.sessions() as session:
        return [[session.get(Message, key).text for key in ids] for ids in hits]


def test_ranks_by_meaning_within_the_chosen_conversation(semantic_client):
    client, _ = semantic_client
    pid = profile(client)
    text = "\n".join(f"14/10/2026, 09:{i:02} - Ali: {line * 12}" for i, line in enumerate(
        ("Python functions. ", "Dinner at the restaurant. ", "Weather today. ")))
    cid = client.post(f"/profiles/{pid}/imports", json={
        "title": "Sample", "date_order": "day-first", "transcript": text}).json()["id"]
    other = ingest(client, pid, "Private restaurant discussion.", day=15)
    assert build(client, pid)["chunks"] >= 3
    assert "restaurant" in search(client, pid, cid, limit=1)[0][0]
    assert all("Private" not in text for texts in search(client, pid, cid) for text in texts)
    assert search(client, pid, other) == [["Private restaurant discussion."]]


def test_new_import_requires_reindex(semantic_client):
    client, _ = semantic_client
    pid = profile(client)
    cid = ingest(client, pid, "Python lesson")
    with pytest.raises(IndexRequired):
        search(client, pid, cid)
    build(client, pid)
    second = ingest(client, pid, "Pasta dinner", day=15)
    with pytest.raises(IndexRequired):
        search(client, pid, cid)
    build(client, pid)
    assert search(client, pid, second) == [["Pasta dinner"]]


def test_failed_rebuild_keeps_previous_snapshot(semantic_client):
    client, embedder = semantic_client
    pid = profile(client)
    cid = ingest(client, pid, "Pasta dinner")
    build(client, pid)
    embedder.fail = True
    with pytest.raises(RetrievalUnavailable):
        build(client, pid)
    embedder.fail = False
    assert search(client, pid, cid) == [["Pasta dinner"]]


def test_system_only_profile_needs_no_embeddings(semantic_client):
    client, embedder = semantic_client
    pid = profile(client)
    cid = client.post(f"/profiles/{pid}/imports", json={
        "title": "Notice", "date_order": "day-first",
        "transcript": "14/10/2026, 09:00 - Messages and calls are encrypted.",
    }).json()["id"]
    assert build(client, pid)["chunks"] == 0
    assert search(client, pid, cid) == [] and embedder.calls == []


def test_index_survives_restart_and_model_change_requires_rebuild(tmp_path):
    path = tmp_path / "echo.db"
    with TestClient(create_app(path, embedder=FakeEmbeddings())) as first:
        pid = profile(first)
        cid = ingest(first, pid, "Pasta dinner")
        build(first, pid)
    with TestClient(create_app(path, embedder=FakeEmbeddings())) as restarted:
        assert search(restarted, pid, cid)
        restarted.app.state.retrieval.embedder.model = "test/new-model"
        with pytest.raises(IndexRequired):
            search(restarted, pid, cid)


@pytest.mark.parametrize("text, kept", [
    ("<Media omitted>", False), ("\u200eimage omitted", False), ("This message was deleted", False),
    ("You deleted this message.", False), ("<attached: photo.jpg>", False), ("the image omitted detail", True), ("ok", True),
])
def test_attachments_and_deleted_messages_are_skipped(text, kept):
    assert usable(Message(message_type="message", text=text)) is kept


def test_chunks_are_bounded_and_keep_exact_offsets(semantic_client):
    client, _ = semantic_client
    pid = profile(client)
    long_text = "سلام🙂 Python " * 100
    ingest(client, pid, long_text)
    ingest(client, pid, "Pasta dinner", day=15)
    with client.app.state.database.sessions() as session:
        messages = list(session.scalars(select(Message).order_by(Message.conversation_id, Message.sequence_number)))
    chunks = make_chunks(messages)
    assert all(len(chunk.text) <= 400 for chunk in chunks)
    split = [chunk for chunk in chunks if "Pasta" not in chunk.text]
    assert "".join(long_text[span["start_char"]:span["end_char"]] for chunk in split for span in chunk.spans) == long_text


def test_partial_batch_failure_publishes_nothing(semantic_client, monkeypatch):
    client, embedder = semantic_client
    pid = profile(client)
    cid = ingest(client, pid, "Pasta " * 4000)
    original = embedder.embed

    def fail_second_batch(texts, **options):
        if embedder.calls:
            raise RuntimeError("Second batch failed")
        return original(texts, **options)

    monkeypatch.setattr(embedder, "embed", fail_second_batch)
    with pytest.raises(RetrievalUnavailable):
        build(client, pid)
    with pytest.raises(IndexRequired):
        search(client, pid, cid)
    assert client.app.state.retrieval.client.list_collections() == []


def test_invalid_vectors_are_rejected(semantic_client):
    client, embedder = semantic_client
    pid = profile(client)
    ingest(client, pid, "Pasta dinner")
    embedder.embed = lambda texts, **_: [[math.nan, 0.0, 1.0] for _ in texts]
    with pytest.raises(RetrievalUnavailable):
        build(client, pid)


def test_local_provider_does_not_load_or_download_on_startup(tmp_path):
    provider = LocalEmbeddings(tmp_path / "model-cache")
    assert "loaded" not in provider.__dict__
    assert not (tmp_path / "model-cache").exists()


def test_import_during_build_does_not_publish_outdated_snapshot(semantic_client, monkeypatch):
    client, embedder = semantic_client
    pid = profile(client)
    ingest(client, pid, "Pasta dinner")
    original = embedder.embed

    def import_during_embedding(texts, **options):
        ingest(client, pid, "Python lesson", day=15)
        return original(texts, **options)

    monkeypatch.setattr(embedder, "embed", import_during_embedding)
    with pytest.raises(IndexRequired):
        build(client, pid)


@pytest.mark.parametrize("operation", ["build", "search"])
def test_errors_do_not_log_profile_ids_or_source_text(semantic_client, caplog, operation):
    client, embedder = semantic_client
    pid = profile(client)
    cid = ingest(client, pid, "Fictional source for privacy test")
    build(client, pid)

    def fail(texts, **_):
        raise RuntimeError("private-source-content from " + pid)

    embedder.embed = fail
    caplog.clear()
    with pytest.raises(RetrievalUnavailable):
        build(client, pid) if operation == "build" else search(client, pid, cid)
    assert "details redacted" in caplog.text
    assert "private-source-content" not in caplog.text and pid not in caplog.text


def test_rebuild_and_deletion_retire_private_snapshots(semantic_client):
    client, _ = semantic_client
    pid = profile(client)
    ingest(client, pid, "private pasta")
    build(client, pid)
    store = client.app.state.retrieval.client
    build(client, pid)
    assert store.count_collections() == 1
    legacy = store.create_collection("echo-legacy-snapshot")
    legacy.add(ids=["old"], embeddings=[[1., 0.]], metadatas=[{"profile_id": pid}], documents=["private pasta"])
    assert client.delete(f"/profiles/{pid}").status_code == 204
    assert store.count_collections() == 0
    with client.app.state.database.sessions() as session:
        assert not session.scalars(select(ChunkTerm.profile_id)).all()


def test_failed_collection_deletion_keeps_profile_for_retry(semantic_client, monkeypatch):
    client, _ = semantic_client
    pid = profile(client)
    ingest(client, pid, "Private pasta")
    build(client, pid)
    store = client.app.state.retrieval.client
    with monkeypatch.context() as patch:
        def fail(_name):
            raise RuntimeError("simulated cleanup failure")
        patch.setattr(store, "delete_collection", fail)
        with pytest.raises(RuntimeError, match="cleanup failure"):
            client.delete(f"/profiles/{pid}")
    assert any(row["id"] == pid for row in client.get("/profiles").json())
    assert client.delete(f"/profiles/{pid}").status_code == 204


def test_exact_words_outside_the_vector_shortlist_are_found(semantic_client):
    client, embedder = semantic_client
    pid = profile(client)
    embedder.embed = lambda texts, **_: [
        [0., 1.] if "locker" in text else [0.6, -0.8] if "decoy" in text else [1., 0.] for text in texts]
    lines = [f"14/10/2026, 09:{i:02} - Ali: decoy {i} " + "x" * 380 for i in range(12)]
    cid = client.post(f"/profiles/{pid}/imports", json={
        "title": "Sample", "date_order": "day-first",
        "transcript": "\n".join(lines + ["14/10/2026, 10:00 - Ali: locker reference QZ-8147"])}).json()["id"]
    build(client, pid)
    assert any("QZ-8147" in text for texts in search(client, pid, cid, "qz-8147", limit=3) for text in texts)


def test_a_long_silence_starts_a_new_passage(semantic_client):
    client, _ = semantic_client
    pid = profile(client)
    client.post(f"/profiles/{pid}/imports", json={"title": "Sample", "date_order": "day-first", "transcript":
                "14/10/2026, 09:00 - Ali: one\n14/10/2026, 09:05 - Sara: two\n14/10/2026, 19:00 - Ali: three"})
    with client.app.state.database.sessions() as session:
        messages = list(session.scalars(select(Message).order_by(Message.sequence_number)))
    assert [chunk.text for chunk in make_chunks(messages)] == ["Ali: one\nSara: two", "Ali: three"]
