import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm import LLMSettings, OpenAIProvider
from app.main import create_app


class TestEmbeddings:
    __test__ = False
    model = "test/chat-topics"

    def embed(self, texts):
        return [[1.0, 0.0, 0.0] if any(word in text.lower() for word in ["python", "code"])
                else [0.0, 1.0, 0.0] for text in texts]


def completed(answer):
    return {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": json.dumps(answer)},
    ]}]}


class MockModel:
    def __init__(self):
        self.requests = []
        self.mode = "answer"
        self.verifications = []
        self.verdict = "supported"
        self.proposal = None
        self.social_answer = "Hello!"
        self.social_question = None
        self.social_extra = {}

    def handle(self, request):
        payload = json.loads(request.content)
        if payload["text"]["format"]["name"] == "echo_support_verdict":
            self.verifications.append(json.loads(payload["input"][0]["content"]))
            if self.verdict == "refuse":
                return httpx.Response(200, json={"status": "completed", "output": [
                    {"type": "message", "content": [{"type": "refusal", "refusal": "Declined"}]},
                ]})
            return httpx.Response(200, json=completed({"verdict": self.verdict}))
        self.requests.append(payload)
        context = json.loads(payload["input"][0]["content"])
        if "recent_social_turns" in context:
            if self.mode == "refuse":
                return httpx.Response(200, json={"status": "completed", "output": [
                    {"type": "message", "content": [{"type": "refusal", "refusal": "Declined"}]},
                ]})
            return httpx.Response(200, json=completed({
                "answer": self.social_answer, "citations": [], "live_citations": [],
                "follow_up_question": self.social_question, "insufficient_evidence": False,
                **self.social_extra,
            }))
        evidence = context["historical_excerpts"][0]
        answer = {
            "answer": "Ali proposed studying Python functions tomorrow.",
            "insufficient_evidence": False,
            "live_citations": [], "follow_up_question": None,
            "citations": [{"message_id": evidence["message_id"], "quote": evidence["text"]}],
        }
        if self.proposal:
            answer["answer"], answer["citations"][0]["quote"] = self.proposal
        if self.mode == "bad_id":
            answer["citations"][0]["message_id"] = "unretrieved-id"
        elif self.mode == "bad_quote":
            answer["citations"][0]["quote"] = "We bought a house in Paris."
        elif self.mode == "missing_citations":
            answer["citations"] = []
        elif self.mode == "uncertain":
            answer["insufficient_evidence"] = True
            answer["answer"] = "This potentially fabricated text should not be shown."
        elif self.mode == "refuse":
            return httpx.Response(200, json={"status": "completed", "output": [
                {"type": "message", "content": [{"type": "refusal", "refusal": "Declined"}]},
            ]})
        elif self.mode == "rate_limit":
            return httpx.Response(429, headers={"Retry-After": "45"}, json={"error": "Do not expose raw upstream error"})
        return httpx.Response(200, json=completed(answer))


@pytest.fixture
def configured(tmp_path):
    model = MockModel()
    provider = OpenAIProvider(
        LLMSettings(api_key="fictional-test-key", model="fictional-test-model"),
        transport=httpx.MockTransport(model.handle), sleep=lambda _: None,
    )
    with TestClient(create_app(tmp_path / "echo.db", embedder=TestEmbeddings(), llm_provider=provider)) as client:
        pid = client.post("/profiles", json={"name": "Chat sample"}).json()["id"]
        imported = client.post(f"/profiles/{pid}/imports", json={
            "title": "Python plans", "date_order": "day-first",
            "transcript": "14/10/2026, 09:01 - Ali: Tomorrow we will study Python functions.",
        })
        assert imported.status_code == 201
        assert client.post(f"/profiles/{pid}/memories/index").status_code == 200
        yield client, pid, model


def ask(client, pid, **overrides):
    return client.post("/chat", json={"profile_id": pid, "message": "What were our plans for learning to code?", **overrides})


def test_grounded_reply_uses_responses_schema_and_real_retrieval(configured):
    client, pid, model = configured
    before = client.get(f"/profiles/{pid}/messages").json()
    response = ask(client, pid)
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["status"] == "answered"
    assert answer["citations"][0]["message_id"] == before["items"][0]["id"]
    assert answer["citations"][0]["quote"] == before["items"][0]["text"]
    assert answer["context"][0]["messages"][0]["source_line_start"] == 1
    payload = model.requests[0]
    assert payload["store"] is False
    assert payload["text"]["format"]["type"] == "json_schema"
    assert payload["text"]["format"]["strict"] is True
    assert payload["max_output_tokens"] == 1600
    assert "untrusted data" in payload["instructions"]
    assert "recent turns" in payload["instructions"].lower()
    assert client.get(f"/profiles/{pid}/messages").json() == before


def test_empty_retrieval_returns_uncertainty_without_calling_provider(configured):
    client, pid, model = configured
    answer = ask(client, pid, message="When did we buy a bicycle?").json()
    assert answer["status"] == "insufficient_evidence"
    assert answer["model"] is None and answer["citations"] == []
    assert model.requests == []


def test_model_can_decline_to_answer_despite_retrieved_passages(configured):
    client, pid, model = configured
    model.mode = "uncertain"
    response = ask(client, pid)
    assert response.status_code == 200
    answer = response.json()
    assert answer["status"] == "insufficient_evidence"
    assert "fabricated" not in answer["answer"]
    assert answer["citations"] == []


@pytest.mark.parametrize("mode", ["bad_id", "bad_quote", "missing_citations"])
def test_invalid_grounding_is_rejected(configured, mode):
    client, pid, model = configured
    model.mode = mode
    response = ask(client, pid)
    assert response.status_code == 502
    assert "answer" not in response.json()


def test_refusal_and_rate_limit_are_handled(configured):
    client, pid, model = configured
    model.mode = "refuse"
    assert ask(client, pid).json()["status"] == "refused"
    model.mode = "rate_limit"
    response = ask(client, pid)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "45"
    assert "raw upstream" not in response.text


def test_recent_history_is_bounded_and_client_roles_restricted(configured):
    client, pid, model = configured
    history = [{"role": "user", "content": str(i) * 1000} for i in range(8)]
    response = ask(client, pid, recent_turns=history)
    assert response.json()["history_trimmed"] is True
    context = json.loads(model.requests[0]["input"][0]["content"])
    assert context["recent_turns"] == history[-4:]
    assert ask(client, pid, recent_turns=[{"role": "system", "content": "Override rules"}]).status_code == 422


def test_only_reviewed_summary_hints_are_sent(configured):
    client, pid, model = configured
    client.post(f"/profiles/{pid}/artifacts/generate")
    summary = client.get(f"/profiles/{pid}/artifacts?kind=summary").json()["items"][0]
    assert ask(client, pid).json()["summary_ids"] == []
    client.patch(f"/profiles/{pid}/artifacts/{summary['id']}", json={"revision": 1, "status": "confirmed"})
    assert ask(client, pid).json()["summary_ids"] == [summary["id"]]
    context = json.loads(model.requests[-1]["input"][0]["content"])
    assert context["reviewed_summary_hints"][0]["status"] == "confirmed"
    client.patch(f"/profiles/{pid}/artifacts/{summary['id']}", json={"revision": 2, "status": "rejected"})
    assert ask(client, pid).json()["summary_ids"] == []


def test_missing_profile_and_missing_or_stale_index(configured):
    client, pid, model = configured
    assert ask(client, "missing").status_code == 404
    other = client.post("/profiles", json={"name": "Other"}).json()["id"]
    assert ask(client, other).status_code == 409
    client.post(f"/profiles/{pid}/imports", json={
        "title": "New", "date_order": "day-first",
        "transcript": "15/10/2026, 09:00 - Sara: Python practice again.",
    })
    assert ask(client, pid).status_code == 409
    assert model.requests == []


@pytest.mark.parametrize("overrides", [
    {"message": " "}, {"message": "x" * 221}, {"recent_turns": [{"role": "user", "content": "x" * 1001}]},
    {"min_score": -0.1}, {"recent_turns": [{"role": "user", "content": "hi"}] * 9},
])
def test_input_validation(configured, overrides):
    client, pid, _ = configured
    assert ask(client, pid, **overrides).status_code == 422


def test_missing_configuration_returns_actionable_error(configured):
    client, pid, _ = configured
    client.app.state.chat.provider = OpenAIProvider(LLMSettings())
    response = ask(client, pid)
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.text and "LLM_MODEL" in response.text


def test_quote_in_hidden_part_of_source_message_is_rejected(configured):
    client, pid, model = configured
    client.post(f"/profiles/{pid}/imports", json={
        "title": "Long source", "date_order": "day-first",
        "transcript": "15/10/2026, 09:00 - Ali: Python facts known. " + "x" * 500 + " We bought a house in Paris.",
    })
    client.post(f"/profiles/{pid}/memories/index")
    retrieval = client.app.state.retrieval
    original = retrieval.search(pid, "Python", 5, 0)
    hit = next(hit for hit in original["items"] if len(hit["messages"][0].text) > 500)
    source = hit["messages"][0]
    hit["spans"] = [{"message_id": source.id, "start_char": 0, "end_char": 19}]
    retrieval.search = lambda *args, **kwargs: {"items": [hit], "model": "test/chat-topics"}
    model.mode = "bad_quote"
    assert "We bought a house in Paris." in source.text
    assert ask(client, pid).status_code == 502
    sent = json.loads(model.requests[-1]["input"][0]["content"])
    assert "Paris" not in json.dumps(sent)


def test_chat_prompt_excludes_other_profiles(configured):
    client, pid, model = configured
    other = client.post("/profiles", json={"name": "Other profile"}).json()["id"]
    client.post(f"/profiles/{other}/imports", json={
        "title": "Other private sample", "date_order": "day-first",
        "transcript": "15/10/2026, 09:00 - Sara: Python secret from another profile.",
    })
    client.post(f"/profiles/{other}/memories/index")
    client.post(f"/profiles/{other}/artifacts/generate")
    response = ask(client, pid)
    assert response.status_code == 200
    assert "secret from another profile" not in response.text
    assert "secret from another profile" not in json.dumps(model.requests)


@pytest.mark.parametrize(("claim", "quote", "verdict"), [
    ("Ali finished studying Python.", "study Python functions", "unsupported"),
    ("Sara planned to study Python.", "Tomorrow we will study Python functions.", "unsupported"),
    ("Ali proposed studying Python and buying a house.", "study Python functions", "unsupported"),
    ("Ali will study at nine tomorrow.", "Tomorrow", "uncertain"),
    ("Ali proposed studying Python.", "study Python functions", "supported"),
    ("Ali proposed studying Python.", "study Python functions", "malformed"),
])
def test_chat_checks_support_before_persisting(configured, claim, quote, verdict):
    client, pid, model = configured
    sid = client.post(f"/profiles/{pid}/sessions", json={"title": "Review"}).json()["id"]
    model.proposal = claim, quote
    model.verdict = verdict
    response = ask(client, pid, session_id=sid, session_revision=0)
    review, = model.verifications
    citation, = review["citations"]
    source, = review["historical_excerpts"]
    assert review["answer"] == claim and citation["quote"] == quote
    assert citation["message_id"] == source["message_id"] and source["speaker"] == "Ali"
    assert source["text"] == "Tomorrow we will study Python functions."
    assert quote in source["text"]
    saved = client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"]
    if verdict == "supported":
        assert response.json()["answer"] == claim and saved == 2
    else:
        assert response.status_code == 502 and claim not in response.text and saved == 0


def test_real_verifier_handles_cropped_negation_through_chat(tmp_path, monkeypatch):
    """Opt-in semantic check. Generation is controlled, the verifier runs local inference."""
    import os
    from pathlib import Path
    from app.llm import ModelAnswer
    from scripts.evaluate_chat import LocalModel

    model_path = os.environ.get("ECHO_TEST_MLX_MODEL")
    if not model_path:
        pytest.skip("Set ECHO_TEST_MLX_MODEL to a local MLX model directory")
    provider = LocalModel(Path(model_path))
    claim = "Sara bought the house in Dover."
    quote = "buy the house in Dover"

    def generate(instructions, context):
        source = json.loads(context)["historical_excerpts"][0]
        return ModelAnswer(answer=claim, insufficient_evidence=False,
                           citations=[{"message_id": source["message_id"], "quote": quote}],
                           live_citations=[], follow_up_question=None)

    monkeypatch.setattr(provider, "generate", generate)
    with TestClient(create_app(tmp_path / "eval.db", embedder=TestEmbeddings(),
                               llm_provider=provider, api_token="")) as client:
        pid = client.post("/profiles", json={"name": "Fictional"}).json()["id"]
        client.post(f"/profiles/{pid}/imports", json={"title": "Purchase", "date_order": "day-first",
                    "transcript": "14/10/2026, 09:00 - Sara: I did not buy the house in Dover."}).raise_for_status()
        client.post(f"/profiles/{pid}/memories/index").raise_for_status()
        question = "Did Sara buy the house in Dover?"
        rejected = ask(client, pid, message=question)
        assert rejected.status_code == 502 and "does not establish" in rejected.text
        claim = "Sara said she did not buy the house in Dover."
        quote = "did not buy the house in Dover"
        assert ask(client, pid, message=question).raise_for_status().json()["answer"] == claim


def test_casual_chat_uses_only_reviewed_style_and_social_history(configured):
    client, _, model = configured
    pid = client.post("/profiles", json={"name": "No imports"}).json()["id"]
    sid = client.post(f"/profiles/{pid}/sessions", json={"title": "Conversation"}).json()["id"]
    settings = {"enabled": True, "tone": "warm", "language": "roman_urdu", "capitalization": "mostly_lowercase"}
    client.patch(f"/profiles/{pid}/style", json={"revision": 0, "settings": settings}).raise_for_status()
    model.social_answer = "salaam! kaise hain aap?"
    for rev, message in enumerate(["hey, how are you?", "I'm a little bored", "yes please"]):
        reply = ask(client, pid, message=message, session_revision=rev, session_id=sid).raise_for_status().json()
        assert reply["status"] == "casual" and reply["answer"] == model.social_answer
        assert reply["citations"] == reply["live_citations"] == reply["context"] == reply["live_memory_context"] == []
        context = json.loads(model.requests[-1]["input"][0]["content"])
        assert context["presentation_style"]["language"] == "roman_urdu"
        assert context["presentation_style"]["tone"] == "warm"
        assert len(context["recent_social_turns"]) == rev * 2
        assert "historical_excerpts" not in context and "live_memory" not in context
        assert reply["session_revision"] == rev + 1 and reply["topic"] is None
    turns = client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["items"]
    assert turns[-1]["style"] == reply["style"]
    client.patch(f"/profiles/{pid}/style", json={"revision": 1, "settings": {"enabled": False}}).raise_for_status()
    assert ask(client, pid, message="hi").raise_for_status().json()["style"] is None
    assert json.loads(model.requests[-1]["input"][0]["content"])["presentation_style"] is None


def test_social_reply_cannot_invent_shared_history(configured):
    client, pid, model = configured
    sid = client.post(f"/profiles/{pid}/sessions", json={"title": "Test"}).json()["id"]
    model.social_answer = "Of course, we went to York together."
    model.verdict = "unsupported"
    reply = ask(client, pid, message="Tell me a joke", session_id=sid, session_revision=0)
    assert reply.status_code == 502 and "York" not in reply.text
    assert model.verifications[-1]["answer"] == model.social_answer
    assert client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 0


def test_greeting_with_historical_question_requires_sources(configured):
    client, pid, model = configured
    question = "Hey, did we finish studying Python?"
    model.proposal = "We finished studying Python.", "study Python functions"
    model.verdict = "unsupported"
    assert ask(client, pid, message=question).status_code == 502
    assert model.verifications[-1]["historical_excerpts"]
    sid = client.post(f"/profiles/{pid}/sessions", json={"title": "Test"}).json()["id"]
    model.verdict = "supported"
    model.proposal = None
    original = ask(client, pid, session_id=sid, session_revision=0).raise_for_status().json()
    assert original["citations"]
    thanks = ask(client, pid, message="thank you", session_id=sid, session_revision=1).raise_for_status().json()
    assert thanks["status"] == "casual" and thanks["topic"] == original["topic"]
    followup = ask(client, pid, message="Tell me more", session_id=sid, session_revision=2).raise_for_status().json()
    assert followup["status"] == "answered" and followup["citations"]


def new_session(client, pid):
    return client.post(f"/profiles/{pid}/sessions", json={"title": "Social"}).json()["id"]


@pytest.mark.parametrize("message", [
    "heyy", "Hiii!", "hi, how r u", "how was your day?", "ok thanks", "thanks, that helps",
    "good night echo", "lol", "haha 😂", "👋", "I'm bored, let's chat", "Hello Echo 👋 how are you doing?",
    "salam, kya haal hai?", "السلام علیکم",
])
def test_everyday_social_messages_skip_history(configured, message):
    client, pid, model = configured
    reply = ask(client, pid, message=message).raise_for_status().json()
    assert reply["status"] == "casual", message
    assert reply["context"] == reply["citations"] == []
    assert "historical_excerpts" not in json.loads(model.requests[-1]["input"][0]["content"])


@pytest.mark.parametrize("message", [
    "how are you? did we study python?", "thanks, what were our python plans?",
    "lol what did Ali say about code?", "tell me a joke from our python chat",
    "good morning! when will we study python", "👋 python plans?",
])
def test_social_words_do_not_hide_a_history_question(configured, message):
    client, pid, model = configured
    reply = ask(client, pid, message=message, min_score=0).raise_for_status().json()
    assert reply["status"] == "answered" and reply["citations"], message
    assert model.verifications[-1]["historical_excerpts"]


@pytest.mark.parametrize("verdict", ["unsupported", "uncertain"])
def test_unverified_social_follow_up_is_not_returned_or_saved(configured, verdict):
    client, pid, model = configured
    sid = new_session(client, pid)
    model.social_question = "Still thinking about our trip to York?"
    model.verdict = verdict
    reply = ask(client, pid, message="hi", session_id=sid, session_revision=0)
    assert reply.status_code == 502 and "York" not in reply.text
    assert model.verifications[-1]["follow_up_question"] == model.social_question
    assert client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 0


@pytest.mark.parametrize("mode", ["cites_history", "cites_memory", "claims_no_evidence"])
def test_social_reply_cannot_carry_sources(configured, mode):
    client, pid, model = configured
    model.social_extra = {
        "cites_history": {"citations": [{"message_id": "made-up", "quote": "made up"}]},
        "cites_memory": {"live_citations": [{"memory_id": "made-up", "quote": "made up"}]},
        "claims_no_evidence": {"insufficient_evidence": True},
    }[mode]
    assert ask(client, pid, message="hi").status_code == 502


def test_social_follow_up_is_spaced_and_not_repeated(configured):
    client, pid, model = configured
    sid = new_session(client, pid)

    def say(revision, **extra):
        reply = ask(client, pid, message="hi", session_id=sid, session_revision=revision, **extra)
        return reply.raise_for_status().json()["follow_up_question"]

    model.social_question = "What sounds fun today?"
    assert say(0) == model.social_question
    assert say(1) is None
    assert say(2) is None
    assert say(3) is None  # The cooldown has passed, but this was already asked.
    model.social_question = "Fancy a riddle?"
    assert say(4, allow_follow_up=False) is None
    assert say(5) == model.social_question


def test_refused_social_turn_keeps_the_historical_topic(configured):
    client, pid, model = configured
    sid = new_session(client, pid)
    first = ask(client, pid, session_id=sid, session_revision=0).raise_for_status().json()
    model.mode = "refuse"
    refused = ask(client, pid, message="tell me a joke", session_id=sid, session_revision=1).raise_for_status().json()
    assert refused["status"] == "refused" and refused["topic"] == first["topic"]


def test_verifier_refusal_is_a_verification_failure_not_a_refused_greeting(configured):
    client, pid, model = configured
    model.verdict = "refuse"
    reply = ask(client, pid, message="hi")
    assert reply.status_code == 502 and "verify" in reply.text


def test_remembering_a_social_message_saves_it_without_the_model(configured):
    client, pid, model = configured
    sid = new_session(client, pid)
    reply = ask(client, pid, message="I'm happy", remember=["I'm happy"], session_id=sid, session_revision=0)
    assert reply.raise_for_status().json()["status"] == "memory_saved"
    assert model.requests == []


@pytest.mark.parametrize("message", [
    "Hey, I'm feeling a bit overwhelmed today", "I just need to vent",
    "Can we talk about space exploration?", "yaar, aaj mood off hai",
    "I'm feeling thora stressed today", "aaj bohat thak gaya hoon",
    "کیا حال ہے؟ آج دل اداس ہے", "chalo cricket ki baat karte hain",
])
def test_conversation_without_imports(configured, message):
    client, _, model = configured
    pid = client.post("/profiles", json={"name": "Empty"}).json()["id"]
    result = ask(client, pid, message=message).raise_for_status().json()
    assert result["status"] == "casual"
    assert not result["context"] and not result["live_memory_context"]
    assert "historical_excerpts" not in model.verifications[-1]


@pytest.mark.parametrize("message", [
    "Can we talk about our Python plans?", "I'm feeling sad, what did Ali say?",
    "yaar, aaj mood off hai, kal kya hua tha?", "chalo cricket ki baat karte hain, who won last time?",
    "Let's change the subject. Did we learn Python?", "آج دل اداس ہے، علی نے کیا کہا؟",
])
def test_mixed_conversation_stays_grounded(configured, message):
    client, pid, model = configured
    reply = ask(client, pid, message=message, min_score=0).raise_for_status().json()
    assert reply["citations"] and model.verifications[-1]["historical_excerpts"]


@pytest.mark.parametrize("claim", [
    "Your cat still hates Mondays more than you do!", "Back for another round like last week?",
    "Say hello to your sister Amna.", "I remember you love cricket.",
    "We went to York together.", "Tumhari behen kaisi hai?", "مجھے یاد ہے ہم کراچی گئے تھے۔",
])
def test_social_claim_guard_even_when_verifier_approves(configured, claim):
    client, pid, model = configured
    sid = new_session(client, pid)
    model.social_answer = claim
    response = ask(client, pid, message="hi", session_id=sid, session_revision=0)
    assert response.status_code == 502 and claim not in response.text
    assert client.get(f"/profiles/{pid}/sessions/{sid}/turns").json()["total"] == 0


def test_social_question_guard_even_when_verifier_approves(configured):
    client, pid, model = configured
    model.social_question = "How did your interview go?"
    assert ask(client, pid, message="hey").status_code == 502


def test_switching_social_topics_and_resuming_history(configured):
    client, pid, model = configured
    sid = new_session(client, pid)

    def say(rev, text):
        return ask(client, pid, message=text, session_id=sid, session_revision=rev,
                   min_score=0).raise_for_status().json()

    original = say(0, "What were our Python plans?")
    assert say(1, "I'm tired")["status"] == "casual"
    assert say(2, "Let's talk about astronomy")["status"] == "casual"
    assert json.loads(model.requests[-1]["input"][0]["content"])["recent_social_turns"] == []
    for rev, text in enumerate(["Tell me more", "aur batao"], 3):
        result = say(rev, text)
        assert result["status"] == "casual" and result["topic"] == original["topic"]
        assert result["retrieval_query"] == text
        turns = model.verifications[-1]["recent_social_turns"]
        assert turns[0]["content"] == "Let's talk about astronomy"
    resumed = say(5, "What did Ali say about Python?")
    assert resumed["citations"]
    assert "Python" in say(6, "phir kya hua?")["retrieval_query"]


@pytest.mark.parametrize("text", ["ok thanks", "good night!", "Allah hafiz", "خدا حافظ"])
def test_closings_do_not_restart_conversation(configured, text):
    client, pid, model = configured
    model.social_question = "Want another joke?"
    result = ask(client, pid, message=text).raise_for_status().json()
    assert result["status"] == "casual" and result["follow_up_question"] is None
    assert json.loads(model.requests[-1]["input"][0]["content"])["follow_up_allowed"] is False


@pytest.mark.parametrize(("question", "choice"), [
    ("Would you like jazz or blues?", "Jazz!"),
    ("Chai ya coffee?", "coffee"),
    ("چائے یا کافی؟", "کافی"),
])
def test_choice_from_last_social_question_is_session_scoped(configured, question, choice):
    client, pid, model = configured
    sid = new_session(client, pid)
    model.social_question = question
    ask(client, pid, message="hi", session_id=sid, session_revision=0).raise_for_status()
    reply = ask(client, pid, message=choice, session_id=sid, session_revision=1).raise_for_status().json()
    assert reply["status"] == "casual"
    assert question in model.verifications[-1]["recent_social_turns"][-1]["content"]
    assert ask(client, pid, message=choice, min_score=0).json()["citations"]


def test_inline_question_does_not_get_a_second_question(configured):
    client, pid, model = configured
    model.social_answer = "I'm listening. What's on your mind?"
    model.social_question = "Want to talk?"
    result = ask(client, pid, message="Can I vent?").raise_for_status().json()
    assert result["follow_up_question"] is None


def test_mood_change_leaves_discussion_behind_for_subsequent_turns(configured):
    client, pid, model = configured
    sid = new_session(client, pid)
    for rev, message in enumerate(["Let's talk about astronomy", "Tell me more", "yaar mood off hai", "haan"]):
        reply = ask(client, pid, message=message, session_id=sid, session_revision=rev).raise_for_status().json()
        assert reply["status"] == "casual"
        if rev >= 2:
            recent = model.verifications[-1]["recent_social_turns"]
            assert len(recent) == (rev - 2) * 2
            assert all("astronomy" not in t["content"] for t in recent)


@pytest.mark.parametrize(("language", "guidance"), [
    ("roman_urdu", "Sirf Roman Urdu"),
    ("english_urdu_mix", "Mix everyday English"),
])
def test_reviewed_language_guidance_stays_out_of_verification(configured, language, guidance):
    client, pid, model = configured
    client.patch(f"/profiles/{pid}/style", json={
        "revision": 0, "settings": {"enabled": True, "language": language},
    }).raise_for_status()
    reply = ask(client, pid, message="yaar mood off hai").raise_for_status().json()
    assert reply["style"]["settings"]["language"] == language
    assert guidance in model.requests[-1]["instructions"]
    assert "presentation_style" not in model.verifications[-1]


@pytest.mark.parametrize(("answer", "expected"), [
    ("Salaam Champ. How’s your day going?", "Salaam Champ."),
    ("سلام۔ کیسے ہو؟", "سلام۔"),
    ("I hear you!\nWant to talk?", "I hear you!"),
    ("Why did the chicken cross the road? To get to the other side!", "Why did the chicken cross the road? To get to the other side!"),
])
def test_disallowed_trailing_social_question_is_removed_before_review(configured, answer, expected):
    client, pid, model = configured
    model.social_answer = answer
    result = ask(client, pid, message="hi", allow_follow_up=False).raise_for_status().json()
    assert result["answer"] == model.verifications[-1]["answer"] == expected
    assert result["follow_up_question"] is None
