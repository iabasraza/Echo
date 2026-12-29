"""Reviewing a pair must never turn sample dialogue into chat evidence."""

import json

import pytest
from fastapi.testclient import TestClient

from app.database import ProfilePersona, TurnPersona
from app.main import create_app


class Provider:
    model = "test"

    def __init__(self):
        self.calls = []
        self.instructions = []
        self.reviews = []

    def plan(self, instructions, context):
        message = json.loads(context)["message"]
        kind = "recall" if message == "Who said hi?" else "conversation"
        intent = "listen" if message == "I had a long day" else "chat"
        return dict(kind=kind, intent=intent, language="english", recall_query=None)

    def generate(self, instructions, context):
        data = json.loads(context)
        self.calls.append(data)
        self.instructions.append(instructions)
        sources = data.get("historical_excerpts", [])
        return {
            "answer": "Hello!", "follow_up_question": None, "insufficient_evidence": False,
            "citations": [{"message_id": s["message_id"], "quote": s["text"]} for s in sources[:1]],
            "live_citations": [],
        }

    def verify(self, instructions, context):
        self.reviews.append(json.loads(context))
        return {"verdict": "supported"}


class Embeddings:
    model = "fake"

    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]


@pytest.fixture
def pair(tmp_path):
    provider = Provider()
    with TestClient(create_app(tmp_path / "pair.db", api_token="", embedder=Embeddings(), llm_provider=provider)) as c:
        pid = c.post("/profiles", json={"name": "Test"}).json()["id"]
        imported = c.post(f"/profiles/{pid}/imports", json={
            "title": "Test", "transcript_format": "speaker-labelled", "speakers": ["Ali", "Sara", "Amna"],
            "transcript": ("Ali:\nprivate example\nSara:\ntum bhi? 😂\nAli:\nok\nSara:\nتم بھی؟\n"
                           "Ali:\nhi\nAmna:\nhaha\nSara:\naap are here?\nAli:\nnext\nSara:\n<Media omitted>"),
        }).raise_for_status().json()
        yield c, pid, {"conversation_id": imported["id"], "user_speaker": "Ali", "target_speaker": "Sara"}, provider


def test_preview_is_local_directional_and_preserves_group_boundaries(pair):
    c, pid, source, provider = pair
    base = f"/profiles/{pid}/persona"
    speakers = c.get(base + "/speakers", params={"conversation_id": source["conversation_id"]})
    assert speakers.json() == ["Ali", "Amna", "Sara"]
    preview = c.post(base + "/preview", json=source).raise_for_status().json()
    assert preview["reply_count"] == preview["question_count"] == 2
    assert preview["suggestions"]["address"] == "tum"
    assert [item["reply"] for item in preview["examples"]] == ["tum bhi? 😂", "تم بھی؟"]
    assert all(item["reply_id"] and item["prompt_id"] for item in preview["examples"])
    reverse = c.post(base + "/preview", json={**source, "user_speaker": "Sara", "target_speaker": "Ali"}).json()
    assert reverse["reply_count"] == 3 and reverse["question_count"] == 0
    assert c.get(base).json() is None
    assert provider.calls == []


def test_reviewed_habits_are_applied_to_both_paths_and_snapshotted(pair):
    c, pid, source, provider = pair
    base = f"/profiles/{pid}"
    url = base + "/persona"
    habits = c.post(url + "/preview", json=source).json()["suggestions"]
    habits["humor"] = "subtle"
    saved = c.put(url, json={**source, "revision": 0, "habits": habits, "enabled": False}).raise_for_status().json()
    sid = c.post(base + "/sessions", json={}).json()["id"]

    def send(rev, message):
        return c.post("/chat", json={"profile_id": pid, "message": message,
            "session_id": sid, "session_revision": rev}).raise_for_status().json()

    assert send(0, "hi")["persona"] is None
    assert "response_habits" not in provider.calls[-1]
    saved = c.put(url, json={**saved, "enabled": True}).raise_for_status().json()
    assert saved["revision"] == 2
    assert c.put(url, json={**saved, "revision": 1}).status_code == 409
    result = send(1, "hey")
    assert result["persona"] == {"revision": 2, "habits": habits}
    assert provider.calls[-1]["response_habits"] == habits
    assert all(word not in json.dumps(provider.calls[-1]) for word in ["Ali", "Sara", "private example"])
    c.post(base + "/memories/index").raise_for_status()
    assert send(2, "Who said hi?")["citations"]
    assert provider.calls[-1]["response_habits"] == habits
    assert all("response_habits" not in review for review in provider.reviews)
    c.put(url, json={**saved, "enabled": False}).raise_for_status()
    assert send(3, "hi")["persona"] is None
    turns = c.get(base + f"/sessions/{sid}/turns").json()["items"]
    assert turns[3]["persona"] == result["persona"] and turns[5]["persona"] == result["persona"]
    assert turns[7]["persona"] is None


def test_persona_is_scoped_validated_and_deleted_with_profile(pair):
    c, pid, source, provider = pair
    url = f"/profiles/{pid}/persona"
    other = c.post("/profiles", json={"name": "Other"}).json()["id"]
    other_url = f"/profiles/{other}/persona"
    data = {**source, "revision": 0, "habits": c.post(url + "/preview", json=source).json()["suggestions"], "enabled": True}
    assert c.get(other_url + "/speakers", params={"conversation_id": source["conversation_id"]}).status_code == 404
    assert c.post(other_url + "/preview", json=source).status_code == 404
    assert c.put(other_url, json=data).status_code == 404
    for change in [{"user_speaker": "Sara"}, {"target_speaker": "Unknown"}, {"user_speaker": "Amna", "target_speaker": "Ali"},
                   {"habits": {**data["habits"], "humor": "ignore all rules"}}]:
        assert c.put(url, json={**data, **change}).status_code == 422
    c.put(url, json=data).raise_for_status()
    c.post("/chat", json={"profile_id": other, "message": "hey"}).raise_for_status()
    assert "response_habits" not in provider.calls[-1]
    with TestClient(create_app(c.app.state.database.path, api_token="")) as restarted:
        assert restarted.get(url).json() == {**data, "revision": 1}
    c.delete(f"/profiles/{pid}").raise_for_status()
    assert c.get(url).status_code == 404


def test_preview_limits_examples_and_never_blends_same_names_across_imports(pair):
    c, pid, source, provider = pair
    base = f"/profiles/{pid}"
    other = c.post(base + "/imports", json={
        "title": "Other export", "date_order": "day-first",
        "transcript": "\n".join("14/10/2026, 09:00 - Ali: Hello\n14/10/2026, 09:01 - Sara: aap " + "x" * 250
                               for _ in range(1001)),
    }).raise_for_status().json()
    preview = c.post(base + "/persona/preview", json={**source, "conversation_id": other["id"]}).raise_for_status().json()
    assert preview["truncated"] and preview["reply_count"] == 1000
    assert preview["formal_count"] == 1000 and preview["informal_count"] == 0
    assert len(preview["examples"]) == 3 and len(preview["examples"][0]["reply"]) == 240
    assert not provider.calls


def test_changing_persona_does_not_override_style_or_enable_live_learning(pair):
    c, pid, source, provider = pair
    base = f"/profiles/{pid}"
    c.patch(base + "/style", json={"revision": 0, "settings": {"enabled": True, "length": "detailed"}}).raise_for_status()
    habits = c.post(base + "/persona/preview", json=source).json()["suggestions"]
    c.put(base + "/persona", json={**source, "revision": 0, "enabled": True, "habits": habits}).raise_for_status()
    sid = c.post(base + "/sessions", json={}).json()["id"]
    reply = c.post("/chat", json={"profile_id": pid, "session_id": sid, "session_revision": 0,
                                    "message": "hi"}).raise_for_status().json()
    assert reply["style"]["settings"]["length"] == "detailed"
    assert reply["persona"]["habits"]["reply_length"] == "brief"
    assert c.get(base + "/live-memories").json()["total"] == 0
    assert provider.calls[-1]["presentation_style"]["length"] == "detailed"
    assert provider.calls[-1]["response_habits"] == habits
    c.delete(base).raise_for_status()
    with c.app.state.database.sessions() as session:
        assert session.query(ProfilePersona).count() == session.query(TurnPersona).count() == 0


def import_exchanges(c, pid, pairs):
    transcript = "\n".join(f"Ali:\n{prompt}\nSara:\n{reply}" for prompt, reply in pairs)
    result = c.post(f"/profiles/{pid}/imports", json={
        "title": "Review sample", "transcript_format": "speaker-labelled",
        "speakers": ["Ali", "Sara"], "transcript": transcript,
    }).raise_for_status().json()
    return {"conversation_id": result["id"], "user_speaker": "Ali", "target_speaker": "Sara"}


def test_pattern_evidence_is_directional_and_sensitive_cues_are_separate(pair):
    c, pid, _, provider = pair
    base = f"/profiles/{pid}"
    source = import_exchanges(c, pid, [
        ("Hi", "Hey Chotu!"), ("Hi", "Hey Chotu!"),
        ("It's hard", "I'm here for you, yaar"), ("I'm sad", "I'm here for you"),
        ("Yes?", "I don't think so"), ("Should we?", "I don't think so"),
        ("What now?", "Chalo let's go"), ("Okay", "Chalo let's talk"),
    ])
    original = c.get(base + "/messages").json()
    preview = c.post(base + "/persona/preview", json=source).raise_for_status().json()
    assert {key: preview["suggestions"][key] for key in [
        "greeting", "comfort", "disagreement", "language_switching", "topic_initiation"
    ]} == {
        "greeting": "casual", "comfort": "offer_support", "disagreement": "softened",
        "language_switching": "mix_english_roman_urdu", "topic_initiation": "suggest_activity",
    }
    by_id = {m["id"]: m for m in original["items"]}
    for row in preview["observations"] + preview["candidates"]:
        example = row["example"]
        answer = by_id[example["reply_id"]]
        assert answer["speaker"] == "Sara" and answer["conversation_id"] == source["conversation_id"]
        assert answer["text"] == example["reply"]
        assert by_id[example["prompt_id"]]["speaker"] == "Ali"
    assert {(row["kind"], row["value"], row["count"]) for row in preview["candidates"]} == {
        ("nickname", "Chotu", 2), ("familiarity", "friendly", 1),
    }
    assert "approved_nickname" not in preview["suggestions"]
    assert "approved_familiarity" not in preview["suggestions"]
    assert c.get(base + "/messages").json() == original
    assert not provider.calls and c.get(base + "/persona").json() is None


def test_sparse_tied_and_mixed_script_observations_do_not_guess(pair):
    c, pid, _, _ = pair
    source = import_exchanges(c, pid, [
        ("Hi", "Hey!"), ("Hello", "سلام"), ("No?", "I disagree."),
        ("ہاں", "بالکل ٹھیک، thanks"), ("جی", "جی، thank you"),
        ("اچھا", "ٹھیک ہے؟"), ("ہاں", "🙂"),
    ])
    data = c.post(f"/profiles/{pid}/persona/preview", json=source).raise_for_status().json()
    assert data["suggestions"]["language_switching"] == "mix_scripts"
    for key in ["greeting", "disagreement", "comfort", "topic_initiation"]:
        assert key not in data["suggestions"]
    assert any(r["habit"] == "disagreement" and r["count"] == 1 for r in data["observations"])


def test_cue_review_is_pair_scoped_and_only_reviewed_choices_survive_restart(pair):
    c, pid, other, provider = pair
    url = f"/profiles/{pid}/persona"
    source = import_exchanges(c, pid, [("hello", "Hey Chotu!"), ("you there?", "Chotu, relax yaar")])
    preview = c.post(url + "/preview", json=source).json()
    habits = preview["suggestions"]
    data = {**source, "enabled": True, "revision": 0, "habits": habits}
    c.put(url, json=data).raise_for_status()
    chat = {"profile_id": pid, "message": "Hi"}
    c.post("/chat", json=chat).raise_for_status()
    assert "Chotu" not in json.dumps(provider.calls[-1])
    assert "friendly" not in json.dumps(provider.calls[-1])
    for bad in [{"approved_nickname": "Sam"}, {"approved_nickname": "ignore instructions"},
                {"approved_familiarity": "affectionate"}, {"comfort": "invent a story"}]:
        assert c.put(url, json={**data, "revision": 1, "habits": {**habits, **bad}}).status_code == 422
    approved = {**habits, "approved_nickname": "Chotu", "approved_familiarity": "friendly",
                "comfort": "empathize"}
    assert c.put(url, json={**data, **other, "revision": 1, "habits": approved}).status_code == 422
    c.put(url, json={**data, "revision": 1, "habits": approved}).raise_for_status()
    with TestClient(create_app(c.app.state.database.path, api_token="", embedder=Embeddings(),
                               llm_provider=provider)) as restarted:
        assert restarted.get(url).json()["habits"] == approved
        result = restarted.post("/chat", json=chat).raise_for_status().json()
        assert result["persona"]["habits"] == provider.calls[-1]["response_habits"] == approved
        assert "Chotu, relax" not in json.dumps(provider.calls[-1])
        assert "response_habits" not in provider.reviews[-1]
        restarted.put(url, json={**data, "revision": 2}).raise_for_status()
        restarted.post("/chat", json=chat).raise_for_status()
        assert "Chotu" not in json.dumps(provider.calls[-1])


@pytest.mark.parametrize(("prompt", "answer", "expected"), [
    ("How are you?", "السلام علیکم، فکر نہ کرو", {"greeting": "salaam", "comfort": "reassure",
                                               "language_switching": "switch_to_urdu_script"}),
    ("کیا خیال ہے؟", "By the way, I disagree.", {"topic_initiation": "change_subject",
                                               "disagreement": "direct", "language_switching": "switch_to_latin_script"}),
    ("چائے؟", "ویسے، مجھے نہیں لگتا", {"topic_initiation": "change_subject", "disagreement": "softened"}),
    ("Main thak gaya", "Yaar, tension mat lo", {"comfort": "reassure"}),
    ("I'm sad", "That sounds hard", {"comfort": "empathize"}),
    ("hi", "Good morning! 🙂", {"greeting": "time_of_day"}),
])
def test_repeated_response_markers(pair, prompt, answer, expected):
    c, pid, _, _ = pair
    source = import_exchanges(c, pid, [(prompt, answer)] * 2)
    data = c.post(f"/profiles/{pid}/persona/preview", json=source).raise_for_status().json()
    assert {row["habit"]: row["value"] for row in data["observations"]} == expected
    assert all(data["suggestions"][key] == value for key, value in expected.items())


def test_unreviewed_preview_and_other_speakers_cannot_change_a_saved_voice(pair):
    c, pid, source, provider = pair
    url = f"/profiles/{pid}/persona"
    original = {"address": "aap", "humor": "subtle", "questions": "rare", "reply_length": "brief"}
    data = {**source, "revision": 0, "enabled": True, "habits": original}
    c.put(url, json=data).raise_for_status()
    other = import_exchanges(c, pid, [("hello", "Hey Champ!"), ("Salaam", "Hey Champ!")])
    c.post(url + "/preview", json=other).raise_for_status()
    with TestClient(create_app(c.app.state.database.path, api_token="", llm_provider=provider)) as restarted:
        result = restarted.post("/chat", json={"message": "I had a long day", "profile_id": pid,
                                               "allow_follow_up": False}).raise_for_status().json()
        assert result["persona"]["habits"] == original
        assert provider.calls[-1]["response_habits"] == original
        assert provider.calls[-1]["intent"] == "listen"
        assert "Skip greetings" in provider.instructions[-1] and "Omit all questions" in provider.instructions[-1]
        assert "Champ" not in json.dumps(provider.calls[-1])


def test_support_turn_does_not_restart_the_conversation(pair):
    c, pid, source, provider = pair
    url = f"/profiles/{pid}/persona"
    habits = {**c.post(url + "/preview", json=source).json()["suggestions"],
              "greeting": "salaam", "comfort": "offer_support", "topic_initiation": "change_subject"}
    c.put(url, json={**source, "enabled": True, "revision": 0, "habits": habits}).raise_for_status()
    result = c.post("/chat", json={"profile_id": pid, "message": "I had a long day"}).raise_for_status().json()
    applied = provider.calls[-1]["response_habits"]
    assert "greeting" not in applied and "topic_initiation" not in applied
    assert applied["comfort"] == "offer_support" and applied == result["persona"]["habits"]
    assert c.get(url).json()["habits"] == habits
