"""Uploading with no options, and remembering what was said in Echo across chats."""

from app.parser.auto import read_transcript
from tests.test_chat import CHAT, chat, section, send, start  # noqa: F401 (chat is a fixture)

US_DATES = """3/14/25, 9:00 PM - Ali: hi
3/15/25, 9:01 PM - Sara: hello
"""


def test_whatsapp_date_order_is_worked_out_from_the_dates():
    assert read_transcript(CHAT)[1:] == ("whatsapp", "day-first")
    long_message = "14/03/2025, 21:00 - Ali: " + "\n".join(f"line {i}" for i in range(30)) + "\n14/03/2025, 21:01 - Sara: wow"
    assert read_transcript(long_message)[1:] == ("whatsapp", "day-first")
    records, kind, order = read_transcript(US_DATES)
    assert (kind, order) == ("whatsapp", "month-first")
    assert records[1].timestamp.day == 15


def test_plain_name_lines_are_read_without_a_list_of_names():
    text = "My chat with Sara\nAli: hi\nSara:\nhey!\nhow are you\nAli: good: busy though\nSara: same\n"
    records, kind, order = read_transcript(text)
    assert (kind, order) == ("speaker-labelled", None)
    assert [(r.speaker, r.text) for r in records] == [
        ("Ali", "hi"), ("Sara", "hey!\nhow are you"), ("Ali", "good: busy though"), ("Sara", "same")]


def test_upload_needs_only_the_transcript(chat):
    client, _ = chat
    base = "/profiles/" + client.post("/profiles", json={"name": "Sara"}).json()["id"]
    body = client.post(base + "/imports", json={"transcript": CHAT}).raise_for_status().json()
    assert (body["transcript_format"], body["date_order"], body["message_count"]) == ("whatsapp", "day-first", 10)
    assert client.post(base + "/imports", json={"transcript": "just some notes"}).status_code == 422


def test_a_new_chat_remembers_what_was_said_in_earlier_ones(chat):
    client, model = chat
    base, first = start(client)
    model.answer = "all the best yaar"
    send(client, base, first, "my driving test is on friday").raise_for_status()
    second = client.post(base + "/sessions", json={}).json()["id"]
    send(client, base, second, "hey").raise_for_status()
    recent = section(model.calls[-1][0], "RECENT CHATS (")
    assert "Ali: my driving test is on friday" in recent
    assert "Sara: all the best yaar" in recent
    # Turns already sent as this chat's history are not repeated.
    send(client, base, second, "guess what happened", revision=1).raise_for_status()
    instructions, messages = model.calls[-1]
    assert section(instructions, "RECENT CHATS (").count("Ali: hey") == 0
    assert messages[0]["content"] == "hey"


def test_older_echo_chats_are_recalled_when_they_match(chat, monkeypatch):
    client, model = chat
    monkeypatch.setattr("app.memory.RECENT_TURNS", 2)
    base, sid = start(client)
    model.answer = "ok"
    revision = 0
    for message in ["my sister Hina got engaged", "lunch was fine", "weather is hot", "watching a movie"]:
        revision = send(client, base, sid, message, revision).raise_for_status().json()["session_revision"]
    other = client.post(base + "/sessions", json={}).json()["id"]
    send(client, base, other, "when is Hina's wedding?").raise_for_status()
    recent = section(model.calls[-1][0], "RECENT CHATS (")
    assert "my sister Hina got engaged" in recent
    assert "lunch was fine" not in recent


def test_first_chat_has_no_echo_memory_yet(chat):
    client, model = chat
    base, sid = start(client)
    send(client, base, sid, "hi").raise_for_status()
    assert section(model.calls[-1][0], "RECENT CHATS (").endswith("(nothing yet)")


def test_settings_and_profile_controls_persist_and_tune_context(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from tests.test_chat import Embeddings, Model

    db_path = tmp_path / "echo.db"
    model = Model()
    with TestClient(create_app(db_path, embedder=Embeddings(), llm_provider=model, api_token="")) as client:
        base, sid = start(client)
        people = client.get(base + "/people").raise_for_status().json()
        assert (people["user_speaker"], people["target_speaker"]) == ("Ali", "Sara")

        renamed = client.patch(base, json={"name": "Sara Profile"}).raise_for_status().json()
        assert renamed["name"] == "Sara Profile"

        initial = client.get("/settings").raise_for_status().json()
        assert initial["echo_memory"] is True
        assert initial["api_key_set"] is False

        updated = client.put("/settings", json={
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:8080/v1",
            "model": "local-test-model",
            "temperature": 0.65,
            "max_output_tokens": 1024,
            "timeout_seconds": 90,
            "memory_passages": 3,
            "example_count": 5,
            "echo_memory": False,
            "recent_turns": 8,
        }).raise_for_status().json()
        assert updated["echo_memory"] is False
        assert updated["memory_passages"] == 3

        send(client, base, sid, "hi").raise_for_status()
        assert "(turned off in settings)" in section(model.calls[-1][0], "RECENT CHATS (")

    # Saved settings reload from SQLite after a restart.
    with TestClient(create_app(db_path, embedder=Embeddings(), api_token="")) as client:
        reloaded = client.get("/settings").raise_for_status().json()
        assert (reloaded["provider"], reloaded["model"], reloaded["temperature"]) == (
            "openai_compatible", "local-test-model", 0.65
        )
        assert (reloaded["echo_memory"], reloaded["memory_passages"]) == (False, 3)


def test_ai_generates_contextual_chat_title_from_conversation(chat):
    client, model = chat
    base, sid = start(client)
    send(client, base, sid, "yaar i have my driving test on friday, super nervous").raise_for_status()
    model.answer = '"Title: Friday Driving Test Nerves."'
    titled = client.post(f"{base}/sessions/{sid}/title").raise_for_status().json()
    assert titled["title"] == "Friday Driving Test Nerves"
    sessions = client.get(f"{base}/sessions").raise_for_status().json()
    assert sessions[0]["title"] == "Friday Driving Test Nerves"


def test_proactive_opener_counter_question_and_followup_backoff(chat):
    client, model = chat
    base, _ = start(client)
    pid = base.split("/")[-1]

    # 1. Model initiates a brand-new conversation on its own.
    model.answer = "oye kidhar gayab ho?\nhow did your interview prep go?"
    opened = client.post("/chat/initiate", json={
        "profile_id": pid, "kind": "opener",
    }).raise_for_status().json()
    sid = opened["session_id"]
    assert opened["session_revision"] == 1
    assert "how did your interview prep go?" in opened["answer"]

    # 2. User answers the model's opening question -> history preserves Turn 1 and coaches reaction!
    model.answer = "arre wah, proud of you!\nab celebration kab de rahe ho?"
    replied = send(client, base, sid, "went super well yaar, solved everything", revision=1).raise_for_status().json()
    assert replied["session_revision"] == 2
    _, prompt_messages = model.calls[-1]
    assert any("how did your interview prep go?" in m["content"] for m in prompt_messages if m["role"] == "assistant")
    assert 'You just asked Ali "how did your interview prep go?"' in prompt_messages[-1]["content"]

    # 3. User goes quiet -> model sends one natural follow-up double-text, then backs off!
    model.answer = "bolo bolo kanjoos mat bano 😂"
    followup = client.post("/chat/initiate", json={
        "profile_id": pid, "session_id": sid, "session_revision": 2, "kind": "followup",
    }).raise_for_status().json()
    assert followup["session_revision"] == 3

    # Automatic second unanswered follow-up is blocked (Kindroid back-off rule).
    blocked = client.post("/chat/initiate", json={
        "profile_id": pid, "session_id": sid, "session_revision": 3, "kind": "followup", "manual": False,
    })
    assert blocked.status_code == 409

    # When user replies next, both consecutive assistant messages merge cleanly into valid alternation.
    model.answer = "done scene hai phir Monal chalte hain"
    send(client, base, sid, "haha friday pakka!", revision=3).raise_for_status()
    roles = [m["role"] for m in model.calls[-1][1]]
    assert all(a != b for a, b in zip(roles, roles[1:]))
