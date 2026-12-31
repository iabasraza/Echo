"""Uploading a chat, choosing the people and talking, with a recorded fake model."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.llm import LLMError
from app.main import create_app

CHAT = """14/03/2025, 21:00 - Ali: yaar interview hai kal, bohat tension hai
14/03/2025, 21:01 - Sara: arre tension na lo
14/03/2025, 21:01 - Sara: tum kar lo gy 😂
20/04/2025, 18:00 - Ali: where are we going for Hina's birthday?
20/04/2025, 18:02 - Sara: Monal
20/04/2025, 18:02 - Sara: 7 baje, late mat hona
02/05/2025, 10:00 - Ali: <Media omitted>
02/05/2025, 10:01 - Sara: haha yeh kya hai 😂
03/05/2025, 09:00 - Ali: آج موسم کیسا ہے؟
03/05/2025, 09:05 - Sara: بہت گرمی ہے یار
"""
TOPICS = ("interview", "birthday", "موسم")


class Embeddings:
    model = "test/topics"

    def embed(self, texts):
        return [[1.0 if topic in text.lower() else 0.0 for topic in TOPICS] + [0.1] for text in texts]


class Model:
    model = "test/model"

    def __init__(self):
        self.calls = []
        self.answer = "Sara: arre Monal gaye thay na 😂"

    def reply(self, instructions, messages):
        self.calls.append((instructions, messages))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def chat(tmp_path):
    model = Model()
    with TestClient(create_app(tmp_path / "echo.db", embedder=Embeddings(), llm_provider=model, api_token="")) as client:
        yield client, model


def start(client, transcript=CHAT, user="Ali", target="Sara"):
    base = "/profiles/" + client.post("/profiles", json={"name": "Friends"}).json()["id"]
    cid = client.post(base + "/imports", json={
        "title": "Chat", "date_order": "day-first", "transcript": transcript}).raise_for_status().json()["id"]
    client.put(base + "/people", json={
        "conversation_id": cid, "user_speaker": user, "target_speaker": target}).raise_for_status()
    client.post(base + "/preparation").raise_for_status()
    sid = client.post(base + "/sessions", json={}).json()["id"]
    return base, sid


def send(client, base, sid, message, revision=0):
    return client.post("/chat", json={
        "profile_id": base.split("/")[-1], "session_id": sid, "session_revision": revision, "message": message})


def section(instructions, title):
    return instructions.split("\n\n" + title, 1)[1].split("\n\n", 1)[0]


def test_reply_uses_voice_and_memories_in_one_call(chat):
    client, model = chat
    base, sid = start(client)
    result = send(client, base, sid, "where did we go for the birthday?").raise_for_status().json()
    assert result["answer"] == "arre Monal gaye thay na 😂"
    (instructions, messages), = model.calls
    assert "You are Sara, texting with Ali" in instructions
    memories = section(instructions, "MEMORIES (")
    assert "[20 April 2025]" in memories and "Sara: Monal" in memories and "Sara: 7 baje" in memories
    assert "😂" in section(instructions, "HOW Sara WRITES")
    assert "Ali: yaar interview hai kal, bohat tension hai\nSara: arre tension na lo\nSara: tum kar lo gy 😂" in instructions
    assert "Media omitted" not in instructions
    assert len(messages) == 1 and messages[0]["content"].startswith("where did we go for the birthday?\n\n[Reply as Sara. ")
    assert "every sentence in English" in messages[0]["content"] and "AI version" in messages[0]["content"]
    assert {"Monal", "7 baje, late mat hona"} <= {item["quote"] for item in result["sources"] if item["speaker"] == "Sara"}


def test_small_talk_also_gets_the_shared_past(chat):
    client, model = chat
    base, sid = start(client)
    send(client, base, sid, "I have another interview tomorrow").raise_for_status()
    assert "[14 March 2025]" in section(model.calls[0][0], "MEMORIES (")


def test_chat_is_saved_and_continues_after_restart(tmp_path):
    path, model = tmp_path / "echo.db", Model()

    def app():
        return TestClient(create_app(path, embedder=Embeddings(), llm_provider=model, api_token=""))

    with app() as client:
        base, sid = start(client)
        send(client, base, sid, "hey").raise_for_status()
    with app() as client:
        send(client, base, sid, "and then?", revision=1).raise_for_status()
        assert [turn["role"] for turn in model.calls[1][1]] == ["user", "assistant", "user"]
        assert send(client, base, sid, "stale", revision=1).status_code == 409
        turns = client.get(f"{base}/sessions/{sid}/turns").json()
        assert turns["total"] == 4 and [turn["role"] for turn in turns["items"]] == ["user", "assistant"] * 2
        assert client.delete(f"{base}/sessions/{sid}").status_code == 204
        assert client.get(base + "/sessions").json() == []
        assert client.get(base + "/messages").json()["total"] == 10


@pytest.mark.parametrize("answer, status", [(LLMError(429, "Busy", "7"), 429), ("Sara:  ", 502)])
def test_failed_reply_saves_nothing(chat, answer, status):
    client, model = chat
    base, sid = start(client)
    model.answer = answer
    assert send(client, base, sid, "hey").status_code == status
    assert client.get(f"{base}/sessions/{sid}").json()["turn_count"] == 0


def test_setup_steps_are_required_and_validated(chat):
    client, model = chat
    base = "/profiles/" + client.post("/profiles", json={"name": "New"}).json()["id"]
    sid = client.post(base + "/sessions", json={}).json()["id"]
    assert send(client, base, sid, "hey").status_code == 409
    cid = client.post(base + "/imports", json={
        "title": "Chat", "date_order": "day-first", "transcript": CHAT}).json()["id"]
    assert client.get(f"{base}/conversations/{cid}/speakers").json() == [
        {"name": "Sara", "message_count": 6}, {"name": "Ali", "message_count": 3}]
    pair = {"conversation_id": cid, "user_speaker": "Ali", "target_speaker": "Sara"}
    for bad in ({"target_speaker": "Ali"}, {"target_speaker": "Nobody"}):
        assert client.put(base + "/people", json={**pair, **bad}).status_code == 422
    client.put(base + "/people", json=pair).raise_for_status()
    assert client.get(base + "/preparation").json()["target_speaker"] == "Sara"
    assert send(client, base, sid, "hey").status_code == 409  # Not indexed yet.
    assert not model.calls


def test_other_conversations_and_profiles_stay_out(chat):
    client, model = chat
    other, _ = start(client, "01/01/2025, 09:00 - Ali: birthday secret\n01/01/2025, 09:01 - Zed: ok", target="Zed")
    base, sid = start(client)
    client.post(base + "/imports", json={
        "title": "Another", "date_order": "day-first",
        "transcript": "01/01/2025, 09:00 - Ali: birthday surprise\n01/01/2025, 09:01 - Omar: ok"}).raise_for_status()
    client.post(base + "/preparation").raise_for_status()
    send(client, base, sid, "birthday").raise_for_status()
    assert "surprise" not in model.calls[0][0] and "secret" not in model.calls[0][0]
    assert send(client, other, sid, "birthday").status_code == 404


def test_people_from_an_earlier_version_are_kept_and_deleted_completely(tmp_path):
    path = tmp_path / "echo.db"
    with TestClient(create_app(path, embedder=Embeddings(), llm_provider=Model(), api_token="")) as client:
        base, sid = start(client)
        send(client, base, sid, "hey").raise_for_status()
    pid = base.split("/")[-1]
    with sqlite3.connect(path) as db:
        turn = db.execute("SELECT id FROM chat_turns LIMIT 1").fetchone()[0]
        cid = db.execute("SELECT id FROM conversations").fetchone()[0]
        db.execute("DELETE FROM participants")
        db.execute("CREATE TABLE profile_personas (profile_id VARCHAR PRIMARY KEY REFERENCES profiles(id), "
                   "conversation_id VARCHAR REFERENCES conversations(id), user_speaker VARCHAR, target_speaker VARCHAR, enabled BOOLEAN)")
        db.execute("INSERT INTO profile_personas VALUES (?, ?, 'Ali', 'Sara', 1)", (pid, cid))
        db.execute("CREATE TABLE live_memories (id VARCHAR PRIMARY KEY, profile_id VARCHAR REFERENCES profiles(id), "
                   "session_id VARCHAR REFERENCES chat_sessions(id), source_turn_id VARCHAR REFERENCES chat_turns(id), content VARCHAR)")
        db.execute("INSERT INTO live_memories VALUES ('a', NULL, ?, ?, 'x'), ('b', ?, NULL, NULL, 'y')", (sid, turn, pid))
        db.execute("CREATE TABLE turn_styles (turn_id VARCHAR PRIMARY KEY REFERENCES chat_turns(id))")
        db.execute("INSERT INTO turn_styles VALUES (?)", (turn,))
    with TestClient(create_app(path, embedder=Embeddings(), llm_provider=Model(), api_token="")) as client:
        assert client.get(base + "/preparation").json()["target_speaker"] == "Sara"
        assert client.delete(base).status_code == 204
    with sqlite3.connect(path) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            assert db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] == 0, table
