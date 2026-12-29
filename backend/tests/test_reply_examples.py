"""Checks at the provider and HTTP boundaries for independent example retrieval."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import ExampleSharing, TurnExamples
from app.main import create_app


class Embeddings:
    model = "local/test"

    def __init__(self):
        self.fail = False
        self.calls = []

    def embed(self, texts):
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError("private failure")
        return [[1., 0., 0.] if "library" in text.lower() else
                [0., 1., 0.] if "nervous" in text.lower() or "butterflies" in text.lower() else
                [0., 0., 1.] for text in texts]


class Model:
    model = "example-test"

    def __init__(self):
        self.plans = []
        self.calls = []
        self.instructions = []
        self.checks = []
        self.kind = "conversation"
        self.intent = "listen"
        self.citation = None
        self.social_answer = "Take a breath. I'm here."

    def plan(self, instructions, context):
        self.plans.append(json.loads(context))
        return dict(kind=self.kind, intent=self.intent, language="english",
                    recall_query="Where was the library?" if self.kind == "mixed" else None)

    def generate(self, instructions, context):
        data = json.loads(context)
        self.calls.append(data)
        self.instructions.append(instructions)
        citations = []
        answer = self.social_answer
        if "historical_excerpts" in data:
            source = data["historical_excerpts"][0]
            answer = "On Oak Street."
            citations = [self.citation or {"message_id": source["message_id"], "quote": source["text"]}]
        return dict(answer=answer, citations=citations, live_citations=[], insufficient_evidence=False,
                    follow_up_question=None)

    def verify(self, instructions, context):
        self.checks.append(json.loads(context))
        return {"verdict": "supported"}


def upload(c, pid, pairs, dated=False):
    lines = [f"{speaker}: {text}" if dated else f"{speaker}:\n{text}" for speaker, text in pairs]
    if dated:
        lines = [f"14/10/2026, 09:00 - {line}" for line in lines]
    options = {"date_order": "day-first"} if dated else {
        "transcript_format": "speaker-labelled", "speakers": ["Ali", "Sara"]}
    return c.post(f"/profiles/{pid}/imports", json={
        "title": "Examples", "transcript": "\n".join(lines), **options,
    }).raise_for_status().json()["id"]


def save(c, pid, cid, enabled=True, reverse=False, **settings):
    url = f"/profiles/{pid}/persona"
    pair = {"conversation_id": cid, "user_speaker": "Sara" if reverse else "Ali",
            "target_speaker": "Ali" if reverse else "Sara"}
    habits = c.post(url + "/preview", json=pair).raise_for_status().json()["suggestions"]
    saved = c.get(url).json() or {}
    return c.put(url, json={**pair, "revision": saved.get("revision", 0),
                            "enabled": enabled, "habits": habits, **settings}).raise_for_status().json()


def send(c, pid, message="I'm nervous", **kwargs):
    return c.post("/chat", json={"profile_id": pid, "message": message, **kwargs})


@pytest.fixture
def example_chat(tmp_path):
    provider = Model()
    with TestClient(create_app(tmp_path / "test.db", llm_provider=provider, embedder=Embeddings(), api_token="")) as c:
        pid = c.post("/profiles", json={"name": "One"}).json()["id"]
        cid = upload(c, pid, [
            ("Ali", "I feel anxious"), ("Sara", "Take it one step at a time."),
            ("Ali", "I'm nervous"), ("Sam", "Another speaker"), ("Sara", "Wrong neighbor"),
            ("Ali", "I'm nervous"), ("Sara", "<Media omitted>"),
            ("Ali", "Butterflies in my stomach"), ("Sara", "You've got this!"),
        ], dated=True)
        yield c, pid, cid, provider


def test_no_examples_without_consent_and_revocation_survives_restart(example_chat):
    c, pid, cid, model = example_chat
    saved = save(c, pid, cid)
    assert send(c, pid).raise_for_status().json()["reply_example_sources"] == []
    assert "reply_examples" not in model.calls[-1]
    assert not c.app.state.retrieval.embedder.calls
    url = f"/profiles/{pid}/persona"
    assert c.put(url, json={**saved, "share_reply_examples": "true"}).status_code == 422
    grant = save(c, pid, cid, share_reply_examples=True)
    assert c.get(url).json()["share_reply_examples"]
    assert c.put(url, json=saved).status_code == 409
    with TestClient(create_app(c.app.state.database.path, llm_provider=model,
                               embedder=Embeddings(), api_token="")) as restarted:
        assert restarted.get(url).json() == grant
        assert send(restarted, pid).json()["reply_example_sources"]
        save(restarted, pid, cid, share_reply_examples=False)
    assert not send(c, pid).json()["reply_example_sources"]
    assert "reply_examples" not in model.calls[-1]
    save(c, pid, cid, enabled=False, share_reply_examples=True)
    assert send(c, pid).json()["persona"] is None
    assert "reply_examples" not in model.calls[-1]


def test_role_order_profile_and_import_scope_and_original_provenance(example_chat):
    c, pid, cid, model = example_chat
    other = c.post("/profiles", json={"name": "Two"}).json()["id"]
    for owner in [pid, other]:
        upload(c, owner, [("Ali", "I'm nervous"), ("Sara", "Private other sample")])
    save(c, pid, cid, share_reply_examples=True)
    base = f"/profiles/{pid}/sessions"
    sid = c.post(base, json={}).json()["id"]
    answer = send(c, pid, session_id=sid, session_revision=0).raise_for_status().json()
    references = answer["reply_example_sources"]
    assert answer["status"] == "casual" and not answer["citations"] and not answer["context"]
    assert len(references) == 2
    assert all(ref["conversation_id"] == cid and ref["source"] == "reply_example" for ref in references)
    assert references[0]["reply_timestamp"].startswith("2026-10-14")
    samples = model.calls[-1]["reply_examples"]
    assert [s["reply"] for s in samples] == ["Take it one step at a time.", "You've got this!"]
    assert "never evidence" in model.instructions[-1]
    assert all(set(s) == {"prompt", "reply"} for s in samples)
    assert "reply_examples" not in json.dumps([model.plans, model.checks])
    assert "Private other" not in json.dumps(model.calls)
    assert "Another speaker" not in json.dumps(model.calls)
    assert "Wrong neighbor" not in json.dumps(model.calls)
    assert not send(c, other).json()["reply_example_sources"]

    save(c, pid, cid, reverse=True)
    assert not send(c, pid).json()["reply_example_sources"]
    save(c, pid, cid, reverse=True, share_reply_examples=True)
    send(c, pid, "Take it one step at a time.").raise_for_status()
    assert model.calls[-1]["reply_examples"][0]["reply"] == "I'm nervous"
    assert "You've got this!" not in json.dumps(model.calls[-1])

    page = c.get(f"{base}/{sid}/turns").json()["items"]
    assert page[0]["reply_example_sources"] == []
    assert page[1]["reply_example_sources"] == references
    path = f"{base}/{sid}/turns/{page[1]['id']}/reply-examples"
    snapshots = c.get(path).raise_for_status().json()
    assert [s["reply"] for s in snapshots] == [s["reply"] for s in samples]
    assert c.get(path.replace(pid, other)).status_code == 404
    sid2 = c.post(base, json={}).json()["id"]
    assert c.get(path.replace(sid, sid2)).status_code == 404
    with c.app.state.database.sessions() as db:
        assert "Take it" not in json.dumps(db.scalar(select(TurnExamples)).sources)
    c.delete(f"/profiles/{pid}").raise_for_status()
    with c.app.state.database.sessions() as db:
        assert db.scalar(select(TurnExamples)) is db.scalar(select(ExampleSharing)) is None


def test_ranking_continuation_deduplication_and_bounds(example_chat):
    c, pid, _, model = example_chat
    c.app.state.retrieval.embedder.fail = True  # Local keyword fallback still works.
    rows = [(f"nervous {word} " + "x" * 180, word + "!" * 220)
            for word in ("exam", "flight", "concert", "interview", "interview")]
    cid = upload(c, pid, [(speaker, text) for prompt, reply in rows for speaker, text in (
        ("Ali", prompt), ("Sara", reply))])
    save(c, pid, cid, share_reply_examples=True)
    model.intent = "continue"
    recent = [{"role": "user", "content": "worried about my exam"}, {"role": "assistant", "content": "flight"}]
    result = send(c, pid, "I'm nervous", recent_turns=recent).raise_for_status().json()
    assert result["reply_example_sources"][0]["prompt_timestamp"] is None
    samples = model.calls[-1]["reply_examples"]
    assert samples[0]["reply"].startswith("exam")
    temporary = send(c, pid, "I'm nervous", recent_turns=recent, temporary_context={}).raise_for_status().json()
    assert temporary["reply_examples"] == [
        {**source, **text} for source, text in zip(temporary["reply_example_sources"], samples)
    ]
    assert not result["reply_examples"]
    assert len(samples) == len({s["reply"] for s in samples}) == 3
    assert all(len(s["prompt"]) <= 120 and len(s["reply"]) <= 180 for s in samples)
    model.intent = "switch"
    assert not send(c, pid, "Astronomy", recent_turns=recent).json()["reply_example_sources"]
    assert "reply_examples" not in model.calls[-1]


def test_example_cannot_supply_history_or_override_an_unavailable_index(example_chat):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    base = f"/profiles/{pid}"
    question = "I'm nervous. Where was the library?"
    model.kind = "mixed"
    assert send(c, pid, question).status_code == 409
    assert not model.calls
    upload(c, pid, [("Ali", "The library was on Oak Street.")], dated=True)
    c.post(base + "/memories/index").raise_for_status()
    result = send(c, pid, question, min_score=0.9).raise_for_status().json()
    sample = result["reply_example_sources"][0]
    assert sample["reply_id"] != result["citations"][0]["message_id"]
    assert "reply_examples" in model.calls[-2]
    assert "reply_examples" not in model.calls[-1]
    assert "step at a time" not in json.dumps([model.calls[-1], model.checks])
    assert result["citations"][0]["quote"] == "The library was on Oak Street."
    model.citation = {"message_id": sample["reply_id"], "quote": "Take it one step at a time."}
    sid = c.post(base + "/sessions", json={}).json()["id"]
    assert send(c, pid, question, min_score=0.9, session_id=sid, session_revision=0).status_code == 502
    assert c.get(f"{base}/sessions/{sid}/turns").json()["total"] == 0
    c.app.state.retrieval.embedder.fail = True
    assert send(c, pid, question).status_code == 503
    model.kind = "conversation"
    assert send(c, pid).raise_for_status().json()["status"] == "casual"


def test_examples_cannot_bypass_review_or_reintroduce_unapproved_nicknames(example_chat):
    c, pid, _, model = example_chat
    cid = upload(c, pid, [("Ali", "I'm nervous"), ("Sara", "Hey Chotu!"),
                          ("Ali", "I'm nervous"), ("Sara", "We went to York together.")])
    save(c, pid, cid, share_reply_examples=True)
    model.social_answer = "We went to York together."
    assert send(c, pid).status_code == 502
    assert "Chotu" not in json.dumps(model.calls)
    assert "York" in json.dumps(model.calls[0]["reply_examples"])
    assert "reply_examples" not in model.calls[1]
    model.social_answer = "We visited York last year."
    assert send(c, pid).status_code == 502
    assert model.checks[-1]["answer"] == model.social_answer
    assert "reply_examples" not in model.checks[-1]


def test_changing_roles_during_lookup_invalidates_the_grant(example_chat):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    embedder = c.app.state.retrieval.embedder
    original = embedder.embed

    def edit(texts):
        save(c, pid, cid, reverse=True, share_reply_examples=True)
        return original(texts)

    embedder.embed = edit
    send(c, pid).raise_for_status()
    assert "reply_examples" not in model.calls[-1]


def test_factual_followup_uses_previous_user_request_and_never_example_search(example_chat):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    upload(c, pid, [("Ali", "The library was on Oak Street.")], dated=True)
    c.post(f"/profiles/{pid}/memories/index").raise_for_status()
    model.intent = "continue"
    model.kind = "recall"
    recent = [{"role": "user", "content": "Which library?"},
              {"role": "assistant", "content": "A made-up location"}]
    result = send(c, pid, "Where exactly?", recent_turns=recent, min_score=0.9).raise_for_status().json()
    assert result["retrieval_query"] == "Which library? | Where exactly?"
    assert result["citations"][0]["quote"] == "The library was on Oak Street."
    assert "reply_examples" not in model.calls[-1]
    assert not result["reply_example_sources"]
    assert "A made-up location" not in json.dumps(model.checks)


def test_cached_model_is_optional_and_repeated_examples_cannot_fill_the_pool(example_chat, tmp_path):
    from app.retrieval import LocalEmbeddings

    c, pid, _, model = example_chat
    messages = [("Ali", "I am worried"), ("Sara", "A little at a time.")]
    messages += [("Ali", "I am nervous!"), ("Sara", "You've got this.")] * 40
    cid = upload(c, pid, messages)
    save(c, pid, cid, share_reply_examples=True)
    embedder = LocalEmbeddings(tmp_path / "empty")
    c.app.state.retrieval.embedder = embedder
    result = send(c, pid, "مجھے گھبراہٹ ہے").raise_for_status().json()
    assert len(result["reply_example_sources"]) == 2
    assert "function" not in vars(embedder)
    assert not embedder.cache_path.exists()
    assert send(c, pid, "unrelated topic").json()["reply_example_sources"] == []
    assert "reply_examples" not in model.calls[-1]


def test_mixed_turn_does_not_resend_a_factual_excerpt_as_an_example(example_chat):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    c.post(f"/profiles/{pid}/memories/index").raise_for_status()
    model.kind = "mixed"
    result = send(c, pid, "I'm nervous. Where was the library?", min_score=0).raise_for_status().json()
    assert result["context"]
    assert not result["reply_example_sources"]
    assert all("reply_examples" not in call for call in model.calls)


def test_reviewed_brief_voice_avoids_unsolicited_interview_questions(example_chat):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    model.social_answer = "You'll be fine. What feels most uncertain?"
    reply = send(c, pid).raise_for_status().json()
    assert reply["answer"] == "You'll be fine."
    assert not reply["follow_up_question"]
    assert model.calls[-1]["follow_up_allowed"] is False
    assert model.calls[-1]["response_habits"]["questions"] == "rare"
    assert "ten words" in model.instructions[-1]
    assert "Express willingness" not in model.instructions[-1]
    assert model.checks[-1]["answer"] == reply["answer"]
    model.intent = "continue"
    model.social_answer = "What would you bake?"
    follow = send(c, pid, "Ask me a practice question", allow_follow_up=False).raise_for_status().json()
    assert follow["answer"] == model.social_answer
    assert follow["follow_up_question"] is None


def test_listening_offer_depends_on_the_reviewed_comfort_choice(example_chat):
    c, pid, cid, model = example_chat
    saved = save(c, pid, cid)
    for habit, cue in (("empathize", "Acknowledge what"), ("reassure", "encouragement"),
                       ("offer_support", "Express willingness")):
        saved = save(c, pid, cid, habits={**saved["habits"], "comfort": habit})
        send(c, pid).raise_for_status()
        assert cue in model.instructions[-1]
        assert ("Express willingness" in model.instructions[-1]) == (habit == "offer_support")
        assert "reply_examples" not in model.calls[-1]


def test_copied_reply_gets_one_fresh_draft_then_normal_claim_checks(example_chat, monkeypatch):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    generate = model.generate
    drafts = iter(["Hey, take it one step at a time!", "One more breath, okay."])

    def draft(*args):
        model.social_answer = next(drafts)
        return generate(*args)

    monkeypatch.setattr(model, "generate", draft)
    reply = send(c, pid).raise_for_status().json()
    assert reply["answer"] == "One more breath, okay."
    assert len(model.calls) == 2 and "reply_examples" in model.calls[0]
    assert model.calls[1] == {k: v for k, v in model.calls[0].items() if k != "reply_examples"}
    assert len(model.checks) == 1 and model.checks[0]["answer"] == reply["answer"]
    assert "reply_examples" not in model.checks[0]


def test_repeated_copy_fails_before_saving_a_turn(example_chat):
    c, pid, cid, model = example_chat
    save(c, pid, cid, share_reply_examples=True)
    base = f"/profiles/{pid}/sessions"
    sid = c.post(base, json={}).json()["id"]
    model.social_answer = "YOU’VE GOT THIS."
    error = send(c, pid, session_id=sid, session_revision=0)
    assert error.status_code == 502 and "writing sample" in error.text
    assert len(model.calls) == 2 and not model.checks
    assert c.get(f"{base}/{sid}/turns").json()["items"] == []


def test_retry_can_use_a_comfort_cue_but_never_override_reviewed_habits():
    from app.voice import Voice

    examples = [{"reply": "Don't worry, you'll do great."}]
    voice = Voice(None, {"habits": {}})
    instructions = voice.retry_guidance("listen", examples)
    assert "encouragement" in instructions and "Don't worry" not in instructions
    assert "encouragement" not in voice.retry_guidance("chat", examples)
    explicit = Voice(None, {"habits": {"comfort": "empathize"}})
    assert "encouragement" not in explicit.retry_guidance("listen", examples)
