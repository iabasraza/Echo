"""A conversation's changing tone is a presentation hint, never a source."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionMood
from app.main import create_app
from test_chat import ask, configured, new_session


def context(model, index=-1):
    return json.loads(model.requests[index]["input"][0]["content"])


def say(client, pid, sid, revision, message="Hello", **extra):
    return ask(client, pid, message=message, session_id=sid, session_revision=revision, **extra)


def test_quiet_turns_check_in_and_topic_switch(configured):
    c, pid, model = configured
    sid = new_session(c, pid)
    model.route(intent="quiet")
    for rev, expected in enumerate([-1, -2, -3, -3]):
        result = say(c, pid, sid, rev, "Can we take things slowly?").raise_for_status().json()
        assert result["mood"]["energy"] == expected
        assert context(model)["echo_mood"]["playfulness"] == expected
    model.route("present", "check_in")
    model.social_answer = "Just feeling a little quiet."
    model.social_question = "Want to keep chatting?"
    reply = say(c, pid, sid, 4, "Why so quiet?").raise_for_status().json()
    assert reply["mood"] == result["mood"]
    assert reply["answer"] == model.social_answer and reply["follow_up_question"] is None
    assert context(model)["echo_mood"]["pace"] == "quiet"
    assert "without giving a cause" in model.requests[-1]["instructions"]
    assert model.verifications[-1]["expected_pace"] == "quiet"
    assert "echo_mood" not in json.dumps([model.planning, model.verifications])
    model.route(intent="switch")
    next_reply = say(c, pid, sid, 5, "Let's talk about music.").raise_for_status().json()
    assert next_reply["mood"]["energy"] == -2 and next_reply["mood"]["playfulness"] == -2
    assert not context(model)["recent_social_turns"]
    assert not context(model)["follow_up_allowed"]
    assert c.get(f"/profiles/{pid}/live-memories").json()["total"] == 0


def test_recovery_over_time_survives_reads_and_restart(configured, monkeypatch):
    c, pid, model = configured
    clock = datetime(2026, 11, 1, tzinfo=timezone.utc)
    monkeypatch.setattr("app.mood.now", lambda: clock)
    sid = new_session(c, pid)
    url = f"/profiles/{pid}/sessions/{sid}"
    model.route(intent="banter")
    for rev in range(3):
        say(c, pid, sid, rev, "Make me laugh").raise_for_status()
    assert context(model)["echo_mood"]["humor"] == "playful"
    with TestClient(create_app(c.app.state.database.path, api_token="")) as restarted:
        for minutes, expected in [(0, 3), (29, 3), (30, 2), (59, 2), (60, 1), (90, 0)]:
            clock = datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes)
            detail = restarted.get(url).raise_for_status().json()
            assert detail["mood"]["playfulness"] == detail["mood"]["energy"] == expected
            assert detail["revision"] == 3
    model.route("present", "check_in")
    say(c, pid, sid, 3, "Why so quiet?").raise_for_status()
    assert context(model)["echo_mood"]["pace"] == "steady"


def test_stateless_mood_is_optional_bounded_and_never_written(configured):
    c, pid, model = configured
    model.route(intent="celebrate")
    first = ask(c, pid, message="I won!").json()
    assert first["mood"]["energy"] == 1 and first["mood"]["playfulness"] == 0
    model.route("present", "check_in")
    ask(c, pid, message="How are you feeling?", mood=first["mood"]).raise_for_status()
    assert context(model)["echo_mood"]["pace"] == "lively"
    fresh = ask(c, pid, message="How are you feeling?").json()
    assert fresh["mood"]["energy"] == 0
    assert context(model)["echo_mood"]["pace"] == "steady"
    model.route(intent="banter")
    off = ask(c, pid, message="Tell me a joke", mood={"enabled": False}).json()
    assert off["mood"]["enabled"] is False and "echo_mood" not in context(model)
    for invalid in [{"energy": 100}, {"enabled": "false"}, {"playfulness": True}, {"reason": "an event"}]:
        assert ask(c, pid, mood=invalid).status_code == 422
    assert c.get(f"/profiles/{pid}/sessions").json() == []
    with c.app.state.database.sessions() as db:
        assert db.scalar(select(SessionMood)) is None


def test_controls_are_scoped_atomic_and_preserve_cooldown(configured):
    c, pid, model = configured
    sid = new_session(c, pid)
    other = new_session(c, pid)
    url = f"/profiles/{pid}/sessions/{sid}"
    model.route(intent="banter")
    model.social_question = "Fancy a riddle?"
    assert say(c, pid, sid, 0).json()["follow_up_question"]
    assert c.get(url.replace(sid, other)).json()["mood"]["energy"] == 0
    foreign = c.post("/profiles", json={"name": "Unrelated"}).json()["id"]
    assert c.patch(url.replace(pid, foreign) + "/mood", json={"action": "reset", "revision": 1}).status_code == 404
    assert say(c, pid, sid, 1, mood={"energy": -3}).status_code == 422
    assert c.patch(url + "/mood", json={"action": "reset", "revision": 0}).status_code == 409
    reset = c.patch(url + "/mood", json={"action": "reset", "revision": 1}).raise_for_status().json()
    assert reset["revision"] == 2 and reset["turn_count"] == 2
    assert reset["mood"]["energy"] == 0 and reset["mood"]["enabled"]
    assert c.patch(url + "/mood", json={"action": "disable", "revision": 2}).json()["mood"]["enabled"] is False
    model.social_question = "Want another joke?"
    result = say(c, pid, sid, 3).raise_for_status().json()
    assert result["follow_up_question"] is None and result["mood"]["energy"] == 0
    assert "echo_mood" not in context(model)
    assert not c.patch(url + "/mood", json={"action": "reset", "revision": 4}).json()["mood"]["enabled"]
    assert c.patch(url + "/mood", json={"action": "enable", "revision": 5}).json()["mood"]["enabled"]
    assert say(c, pid, sid, 6).json()["mood"]["playfulness"] == 1
    c.delete(f"/profiles/{pid}").raise_for_status()
    with c.app.state.database.sessions() as db:
        assert db.get(SessionMood, sid) is None


def test_mixed_mood_cannot_modify_recall_or_establish_memory(configured):
    c, pid, model = configured
    sid = new_session(c, pid)
    model.route("mixed", "listen", query="What were our Python plans?")
    mixed = say(c, pid, sid, 0, "I'm worried. What were our Python plans?").raise_for_status().json()
    assert context(model, -2)["echo_mood"]["pace"] == "quiet"
    assert "echo_mood" not in context(model)
    assert mixed["citations"][0]["quote"] == "Tomorrow we will study Python functions."
    model.route("recall")
    same = say(c, pid, sid, 1, "What were our Python plans?").raise_for_status().json()
    assert same["mood"] == mixed["mood"] and same["citations"] == mixed["citations"]
    assert "echo_mood" not in context(model)
    assert "echo_mood" not in json.dumps(model.verifications)
    assert c.get(f"/profiles/{pid}/live-memories").json()["total"] == 0
    remembered = say(c, pid, sid, 2, "I like books", remember=["I like books"]).json()
    assert remembered["mood"] == same["mood"]
    c.patch(f"/profiles/{pid}/live-memories/{remembered['saved_memory_ids'][0]}",
            json={"active": False}).raise_for_status()
    assert c.get(f"/profiles/{pid}/sessions/{sid}").json()["mood"]["energy"] == 0


@pytest.mark.parametrize("answer", ["Please don't go.", "You owe me a reply.", "You made me sad.", "Don't leave me."])
def test_pressure_cannot_change_mood_or_save_an_exchange(configured, answer):
    c, pid, model = configured
    sid = new_session(c, pid)
    model.route(intent="quiet")
    model.social_answer = answer
    assert say(c, pid, sid, 0).status_code == 502
    session = c.get(f"/profiles/{pid}/sessions/{sid}").json()
    assert session["revision"] == 0 and session["mood"]["energy"] == 0
    model.mode = "refuse"
    refusal = say(c, pid, sid, 0).json()
    assert refusal["status"] == "refused" and refusal["mood"]["energy"] == 0


def test_reset_while_generating_cancels_inflight_mood_change(configured, monkeypatch):
    c, pid, model = configured
    sid = new_session(c, pid)
    model.route(intent="banter")
    url = f"/profiles/{pid}/sessions/{sid}"
    provider = c.app.state.chat.provider
    original = provider.generate

    def reset(*args):
        c.patch(url + "/mood", json={"action": "reset", "revision": 0}).raise_for_status()
        return original(*args)

    monkeypatch.setattr(provider, "generate", reset)
    assert say(c, pid, sid, 0).status_code == 409
    saved = c.get(url).json()
    assert saved["turn_count"] == 0 and saved["mood"]["energy"] == 0
