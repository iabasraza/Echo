"""Temporary chat, explicit retention and upgrades from session-only memory."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import MemoryTerm
from app.main import create_app
from app.maintenance import delete_profile_data
from test_chat import ask, configured
from test_sessions import ConversationProvider, new_session, save_memory, setup


def test_temporary_conversation_mood_and_recall_leave_database_untouched(configured):
    client, pid, model = configured
    database = client.app.state.database
    before = database.path.read_bytes()
    model.route("present", "quiet")
    model.social_answer = "I took a slow walk by the river."
    first = ask(client, pid, message="Quiet day?", temporary_context={}).raise_for_status().json()
    assert first["session_id"] is None and first["mood"]["energy"] == -1
    history = [{"role": "user", "content": "Quiet day?"},
               {"role": "assistant", "content": first["answer"]}]
    model.route("present", "continue")
    model.social_answer = "The river was so still."
    second = ask(client, pid, message="What was it like?", recent_turns=history,
                 temporary_context=first["temporary_context"], mood=first["mood"]).raise_for_status().json()
    assert model.planning[-1]["previous_kind"] == "present"
    prompt = json.loads(model.requests[-1]["input"][0]["content"])
    assert prompt["recent_social_turns"] == history and prompt["echo_mood"]["pace"] == "quiet"
    assert second["saved_memory_ids"] == []
    model.route("recall")
    recalled = ask(client, pid, temporary_context={}).raise_for_status().json()
    assert model.planning[-1]["recent_turns"] == []
    assert model.planning[-1]["previous_kind"] is None
    assert recalled["citations"] and recalled["mood"]["energy"] == 0
    assert database.path.read_bytes() == before


def test_saving_chat_does_not_teach_other_chats(configured):
    client, pid, model = configured
    sid = new_session(client, pid)
    model.route("present")
    model.social_answer = "I planted a lemon tree today."
    ask(client, pid, session_id=sid, session_revision=0, message="I planted a peach tree. You?").raise_for_status()
    assert client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 2
    assert client.get(f"/profiles/{pid}/live-memories").json()["total"] == 0
    model.route("recall")
    recall = ask(client, pid, message="Which trees did we plant?", temporary_context={}, min_score=1)
    assert recall.json()["live_memory_context"] == []
    assert "tree" not in json.dumps(model.planning[-1]["recent_turns"])
    assert ask(client, pid, session_id=sid, session_revision=1, temporary_context={}).status_code == 422


def test_standalone_memory_only_saves_user_statement_and_is_profile_scoped(setup):
    client, pid, provider = setup
    url = f"/profiles/{pid}/live-memories"
    fact = "I live in Karachi."
    for body in [{"content": " "}, {"content": "x" * 221}, {"content": fact, "role": "assistant"}]:
        assert client.post(url, json=body).status_code == 422
    memory = client.post(url, json={"content": fact}).raise_for_status().json()
    assert memory["session_id"] is None and memory["source_turn_id"] is None
    assert provider.plans == provider.contexts == []
    assert client.get(f"/profiles/{pid}/sessions").json() == []
    assert client.get(url).json()["items"] == [memory]
    mid = memory["id"]
    other = client.post("/profiles", json={"name": "Other"}).json()["id"]
    assert client.delete(f"/profiles/{other}/live-memories/{mid}").status_code == 404
    assert client.get(f"/profiles/{other}/live-memories").json()["total"] == 0
    query = {"message": "Where do I live?", "temporary_context": {}}
    assert ask(client, other, **query).json()["live_memory_context"] == []
    assert ask(client, pid, message=query["message"]).json()["live_memory_context"] == []
    result = ask(client, pid, **query).raise_for_status().json()
    assert result["live_citations"] == [{"memory_id": mid, "quote": fact}]
    assert client.get(f"/profiles/{pid}/sessions").json() == []
    sid = new_session(client, pid)
    saved = ask(client, pid, session_id=sid, session_revision=0, message=query["message"]).raise_for_status()
    assert saved.json()["live_citations"] == result["live_citations"]
    assert client.patch(f"{url}/{mid}", json={"active": False}).is_success
    calls = len(provider.plans)
    stale = ask(client, pid, temporary_context=result["temporary_context"],
                recent_turns=[{"role": "assistant", "content": result["answer"]}])
    assert stale.status_code == 412 and len(provider.plans) == calls
    assert ask(client, pid, **query).json()["status"] == "insufficient_evidence"
    assert client.patch(f"{url}/{mid}", json={"active": True}).is_success
    assert ask(client, pid, **query).json()["live_citations"]
    assert client.delete(f"{url}/{mid}").status_code == 204
    assert client.get(url).json()["total"] == 0
    assert client.patch(f"{url}/{mid}", json={"active": True}).status_code == 404
    assert ask(client, pid, **query).json()["live_citations"] == []
    assert client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 2
    with client.app.state.database.sessions() as session:
        assert session.scalar(select(MemoryTerm)) is None


@pytest.mark.parametrize("saved", [False, True])
def test_delete_during_generation_discards_reply(setup, saved):
    client, pid, provider = setup
    sid = new_session(client, pid)
    mid = save_memory(client, pid, sid)["saved_memory_ids"][0]
    provider.on_generate = lambda: client.delete(f"/profiles/{pid}/live-memories/{mid}").raise_for_status()
    options = {"session_id": sid, "session_revision": 1} if saved else {"temporary_context": {}}
    result = ask(client, pid, **options)
    assert result.status_code == (409 if saved else 412)
    assert client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 2
    assert client.get(f"/profiles/{pid}/live-memories").json()["total"] == 0


def test_upgrade_keeps_existing_turns_memory_and_terms(tmp_path):
    path = tmp_path / "upgrade.db"

    def app():
        return create_app(path, llm_provider=ConversationProvider(), api_token="")

    with TestClient(app()) as client:
        pid = client.post("/profiles", json={"name": "Existing"}).json()["id"]
        sid = new_session(client, pid)
        mid = save_memory(client, pid, sid)["saved_memory_ids"][0]
        url = f"/profiles/{pid}/live-memories"
        original = client.get(url).json()
    # Reproduce the schema before standalone statements, including existing references.
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE legacy (
                id VARCHAR PRIMARY KEY, session_id VARCHAR NOT NULL REFERENCES chat_sessions(id),
                source_turn_id VARCHAR NOT NULL REFERENCES chat_turns(id), content VARCHAR NOT NULL,
                active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, UNIQUE(source_turn_id, content)
            );
            INSERT INTO legacy SELECT id, session_id, source_turn_id, content, active, created_at FROM live_memories;
            DROP TABLE live_memories;
            ALTER TABLE legacy RENAME TO live_memories;
        """)
    with TestClient(app()) as upgraded:
        assert upgraded.get(url).json() == original
        assert upgraded.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 2
        assert ask(upgraded, pid, temporary_context={}).json()["live_citations"][0]["memory_id"] == mid
        upgraded.post(url, json={"content": "My cat is called June."}).raise_for_status()
    with TestClient(app()) as restarted:
        assert restarted.get(url).json()["total"] == 2
        state = restarted.app.state
        assert delete_profile_data(state.database, state.retrieval, pid)
    with sqlite3.connect(path) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT COUNT(*) FROM memory_terms").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM live_memories").fetchone() == (0,)
