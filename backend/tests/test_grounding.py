"""Adversarial approvals and multilingual controls at the chat boundary."""

import json

import pytest
from fastapi.testclient import TestClient

from app.llm import InvalidDraft, LLMError
from app.main import create_app
from test_reply_examples import Embeddings, Model, save, send, upload


class Drafts(Model):
    """The verifier trusts every answer to exercise the independent checks."""
    def __init__(self):
        super().__init__()
        self.kind = "recall"
        self.intent = "chat"
        self.language = "english"
        self.answer = "Bogus"
        self.quote = None
        self.query = None

    def plan(self, instructions, context):
        return dict(kind=self.kind, intent=self.intent, language=self.language, recall_query=self.query)

    def generate(self, instructions, context):
        data = json.loads(context)
        if "historical_excerpts" not in data:
            if isinstance(self.social_answer, Exception):
                raise self.social_answer
            return super().generate(instructions, context)
        self.calls.append(data)
        rows = data["historical_excerpts"]
        live = not rows
        key = "memory_id" if live else "message_id"
        source = next(row for row in (rows or data["live_memory"]) if self.quote in row["text"])
        citation = {key: source[key], "quote": self.quote}
        return dict(answer=self.answer, citations=[] if live else [citation],
                    live_citations=[citation] if live else [], insufficient_evidence=False,
                    follow_up_question=None)


@pytest.fixture
def chat(tmp_path):
    model = Drafts()
    with TestClient(create_app(tmp_path / "fiction.db", embedder=Embeddings(),
                               llm_provider=model, api_token="")) as client:
        pid = client.post("/profiles", json={"name": "Fiction"}).json()["id"]
        yield client, pid, model


def index(c, pid, *messages):
    upload(c, pid, [("Sara", text) for text in messages], dated=True)
    c.post(f"/profiles/{pid}/memories/index").raise_for_status()


@pytest.mark.parametrize("language,question,source", [
    ("english", "In which city did Sara book a room?", "I didn't book a room in Denver."),
    ("roman_urdu", "Sara ne kis shehar mein kamra book kiya?", "Maine Multan mein kamra book nahi kiya."),
    ("urdu", "سارہ نے کس شہر میں کمرہ بک کیا؟", "ملتان میں کمرہ بک نہیں کیا۔"),
    ("english", "Which city was the room in?", "Should we get a room in Manila?"),
    ("english", "Which city was the room in?", "I cancelled the room in London."),
    ("english", "How much did Sara spend on the bus?", "The bus left at 9."),
    ("roman_urdu", "Bus ka kiraya kitne paise tha?", "Bus subah nikli thi."),
    ("urdu", "بس کا کرایہ کیا تھا؟", "بس صبح نکلی تھی۔"),
    ("english", "What was the price of the bus ticket?", "Did you pay $8 for the bus ticket?"),
])
def test_no_confirmation_abstains_before_drafting(chat, language, question, source):
    c, pid, model = chat
    model.language = language
    index(c, pid, source)
    result = send(c, pid, question, min_score=0).raise_for_status().json()
    assert result["status"] == "insufficient_evidence"
    assert not result["citations"] and not model.calls


def test_changed_destination_needs_exact_quote_from_the_confirming_clause(chat):
    c, pid, model = chat
    index(c, pid, "I cancelled Bristol and booked a train to Chester.")
    model.language = "roman_urdu"
    prompt = "Train kis shehar ki thi?"
    for answer, quote in [("Bristol", "Bristol"), ("Chesterfield", "Chester"),
                          ("Chester", "train"), ("Chester and a trip to the beach", "Chester")]:
        model.answer, model.quote = answer, quote
        result = send(c, pid, prompt, min_score=0).raise_for_status().json()
        assert result["status"] == "insufficient_evidence"
        assert answer not in result["answer"] and not result["citations"]
    model.answer, model.quote = "Chester", "booked a train to Chester"
    result = send(c, pid, prompt, min_score=0).raise_for_status().json()
    assert result["answer"] == "Chester"
    assert result["citations"][0]["quote"] == model.quote
    assert len(model.checks) == 1


def test_mixed_no_price_does_not_turn_silence_into_free_travel(chat):
    c, pid, model = chat
    index(c, pid, "Bus ki ticket le li.")
    model.kind, model.language, model.query = "mixed", "urdu", "Ticket ki keemat kya thi?"
    model.social_answer = "Bas chai pi raha hoon."
    result = send(c, pid, "Kya haal hai? " + model.query, min_score=0).raise_for_status().json()
    assert result["answer"][:result["conversational_length"]] == model.social_answer
    assert result["answer"].endswith("Mujhe theek se yaad nahi. Zara yaad dilaoge?")
    assert result["status"] == "insufficient_evidence" and not result["citations"]
    assert len(model.calls) == 1 and model.calls[0]["language"] == "roman_urdu"


@pytest.mark.parametrize("value,expected", [
    ("£42.50", "answered"), ("£42", "insufficient_evidence"), ("50", "insufficient_evidence"),
    ("$42.50", "insufficient_evidence"), ("free", "insufficient_evidence"),
])
def test_explicit_fare_currency_and_decimals(chat, value, expected):
    c, pid, model = chat
    model.quote = "The bus fare was £42.50."
    index(c, pid, model.quote)
    model.answer = value
    result = send(c, pid, "How much was the bus fare?", min_score=0).raise_for_status().json()
    assert result["status"] == expected
    assert bool(result["citations"]) == (expected == "answered")


def test_live_price_is_separate_and_retraction_removes_support(chat):
    c, pid, model = chat
    model.quote, model.answer = "Bus fare was 600 rupees.", "600 rupees"
    url = f"/profiles/{pid}/live-memories"
    memory = c.post(url, json={"content": model.quote}).raise_for_status().json()
    prompt = "What was the bus fare?"
    result = send(c, pid, prompt, temporary_context={}).raise_for_status().json()
    assert not result["citations"] and result["live_citations"][0]["memory_id"] == memory["id"]
    c.patch(url + "/" + memory["id"], json={"active": False}).raise_for_status()
    after = send(c, pid, prompt, temporary_context={}).raise_for_status().json()
    assert after["status"] == "insufficient_evidence" and "600" not in after["answer"]


def test_cropping_a_live_memory_cannot_reverse_a_denial(chat):
    c, pid, model = chat
    c.post(f"/profiles/{pid}/live-memories",
           json={"content": "I did not take the ferry."}).raise_for_status()
    model.answer, model.quote = "You took the ferry.", "take the ferry"
    result = send(c, pid, "What did I say about the ferry?", temporary_context={})
    assert result.status_code == 502 and model.answer not in result.text
    assert model.checks[-1]["live_citations"][0]["quote"] == model.quote


def test_only_the_item_explicitly_marked_free_can_have_a_zero_price(chat):
    c, pid, model = chat
    model.quote, model.answer = "The ferry was free.", "free"
    index(c, pid, model.quote, "I took a taxi home.")
    taxi = send(c, pid, "How much was the taxi?", min_score=0).raise_for_status().json()
    assert taxi["status"] == "insufficient_evidence" and not taxi["citations"]
    assert not model.calls
    ferry = send(c, pid, "How much was the ferry?", min_score=0).raise_for_status().json()
    assert ferry["answer"] == "free" and ferry["citations"][0]["quote"] == model.quote


@pytest.mark.parametrize("source,quote,claim", [
    ("I did not take the ferry.", "take the ferry", "Sara took the ferry."),
    ("Maine gaari nahi li.", "gaari", "Sara ne gaari li."),
    ("میں نے گاڑی نہیں لی۔", "گاڑی", "سارہ نے گاڑی لی۔"),
    ("I bought a sandwich.", "sandwich", "The sandwich cost 40 rupees."),
])
def test_false_approvals_never_save_an_unsupported_claim(chat, source, quote, claim):
    c, pid, model = chat
    model.answer, model.quote = claim, quote
    index(c, pid, source)
    base = f"/profiles/{pid}/sessions"
    sid = c.post(base, json={}).json()["id"]
    error = send(c, pid, "What did Sara say?", min_score=0, session_id=sid, session_revision=0)
    assert error.status_code == 502 and claim not in error.text
    assert c.get(f"{base}/{sid}/turns").json()["total"] == 0
    assert model.checks[0]["answer"] == claim


@pytest.mark.parametrize("bad", ["Tumhara interview ho gaya.", "تم نے کر لیا۔",
                                  InvalidDraft(502, "No JSON")])
def test_roman_support_recovery_is_reviewed_and_never_repeats_sample(chat, bad):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", "Ghabrahat ho rahi hai"), ("Sara", "Haan, tum kar loge.")], dated=True)
    save(c, pid, cid, share_reply_examples=True)
    model.kind, model.intent, model.language = "conversation", "listen", "urdu"
    model.social_answer = bad
    result = send(c, pid, "Ghabrahat ho rahi hai", temporary_context={}).raise_for_status().json()
    assert result["status"] == "casual" and result["answer"] == "himaat karo, tum karlo gy"
    assert result["answer"] == model.checks[-1]["answer"] and result["answer"].isascii()
    assert not result["citations"] and not result["follow_up_question"]
    model.social_answer = LLMError(429, "Throttled")
    assert send(c, pid, "Ghabrahat ho rahi hai").status_code == 429


def test_code_switching_and_explicit_style_take_precedence(chat):
    c, pid, model = chat
    model.kind = "conversation"
    message = "Can we talk kal ke liye?"
    send(c, pid, message).raise_for_status()
    assert model.calls[-1]["language"] == "english_urdu_mix"
    c.patch(f"/profiles/{pid}/style", json={
        "revision": 0, "settings": {"enabled": True, "language": "english"},
    }).raise_for_status()
    send(c, pid, message).raise_for_status()
    assert model.calls[-1]["language"] == "english"


@pytest.mark.parametrize("message", [
    "Aur sunao, din kaisa guzra?", "Aaj kya kar rahe ho?", "Kia kr rhy ho?",
    "آج دن کیسا گزرا؟", "آج کیا کر رہی ہو؟",
])
def test_asking_about_the_day_is_distinct_from_asking_about_mood(chat, message):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", "Hotel book kar liya?"), ("Sara", "Book nahi kiya.")], dated=True)
    save(c, pid, cid, share_reply_examples=True)
    model.kind, model.intent, model.language = "present", "check_in", "english"
    model.social_answer = "Bas thora kaam tha." if message.isascii() else "بس تھوڑا کام تھا۔"
    result = send(c, pid, message, temporary_context={}).raise_for_status().json()
    assert result["status"] == "casual" and model.calls[-1]["intent"] == "chat"
    assert model.calls[-1]["language"] == ("roman_urdu" if message.isascii() else "urdu")
    assert not result["reply_example_sources"] and "expected_pace" not in model.checks[-1]
    assert "echo_mood" not in model.calls[-1]
    model.social_answer = "Bas thora chup hoon."
    model.language = "roman_urdu"
    send(c, pid, "Aaj itne chup kyun ho?").raise_for_status()
    assert model.calls[-1]["intent"] == "check_in" and model.checks[-1]["expected_pace"] == "steady"


def test_mixed_day_cue_retains_matching_style_and_separates_history(chat):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", "Din kaisa guzra?"), ("Sara", "Bas theek tha."),
                          ("Ali", "Kya liya?"), ("Sara", "Ticket le li.")], dated=True)
    save(c, pid, cid, share_reply_examples=True)
    model.kind, model.intent, model.language = "present", "check_in", "roman_urdu"
    model.social_answer = "Aaj thora kaam tha."
    send(c, pid, "Din kaisa guzra?").raise_for_status()
    assert [pair["reply"] for pair in model.calls[-1]["reply_examples"]] == ["Bas theek tha."]
    c.post(f"/profiles/{pid}/memories/index").raise_for_status()
    model.kind = "mixed"
    model.query = "Ticket ki keemat kya thi?"
    result = send(c, pid, "Din kaisa guzra aur " + model.query, min_score=0).raise_for_status().json()
    assert model.calls[-1]["message"] == "Din kaisa guzra"
    assert model.calls[-1]["intent"] == "chat"
    assert "reply_examples" not in model.calls[-1]  # Retrieved evidence stays out of the social draft.
    assert result["status"] == "insufficient_evidence" and not result["citations"]
    assert result["retrieval_query"] == model.query


def test_mixed_question_keeps_the_language_switch_without_sending_the_history(chat):
    c, pid, model = chat
    model.kind, model.language = "mixed", "roman_urdu"
    model.social_answer = "Pretty quiet, bas kaam chal raha hai."
    model.query = "Taxi ka kiraya kitne paise tha?"
    result = send(c, pid, "How was your afternoon aur " + model.query).raise_for_status().json()
    assert model.calls[0]["language"] == "english_urdu_mix"
    assert "Taxi" not in model.calls[0]["message"]
    assert result["answer"].startswith(model.social_answer)
    assert result["status"] == "insufficient_evidence"


def test_unrelated_urdu_examples_do_not_match_on_identical_vectors_alone(chat):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", "آج بہت گھبراہٹ ہے"), ("Sara", "حوصلہ رکھو"),
                          ("Ali", "کل کہاں چلیں؟"), ("Sara", "بازار چلتے ہیں")], dated=True)
    save(c, pid, cid, share_reply_examples=True)
    model.kind = "conversation"
    model.social_answer = "آرام سے بات کرو۔"
    send(c, pid, "گھبراہٹ ہے").raise_for_status()
    assert [item["reply"] for item in model.calls[0]["reply_examples"]] == ["حوصلہ رکھو"]


@pytest.mark.parametrize("question", [
    "Ask me a practice question.",
    "Us ki mashq ke liye ek sawal karo.",
    "اس کی مشق کے لیے ایک سوال کرو۔",
])
def test_practice_uses_current_topic_without_disclosing_archived_task(chat, question):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", question), ("Sara", "Start your speech about rain.")], dated=True)
    save(c, pid, cid, share_reply_examples=True)
    model.kind, model.intent = "conversation", "banter"
    model.social_answer = "How would you park on a hill?"
    earlier = [{"role": "user", "content": "I'm taking my driving test."}]
    result = send(c, pid, question, recent_turns=earlier).raise_for_status().json()
    assert result["answer"] == model.social_answer
    assert not result["reply_example_sources"] and not result["follow_up_question"]
    assert not c.app.state.retrieval.embedder.calls
    assert model.calls[0]["recent_social_turns"] == earlier
    assert model.calls[0]["intent"] == "continue"
    assert "speech" not in json.dumps(model.calls)


def test_requested_exercise_cannot_reroute_a_history_question(chat):
    c, pid, model = chat
    model.quote = "We discussed a practice question about trees."
    model.answer = "A question about trees."
    index(c, pid, model.quote)
    result = send(c, pid, "What practice question did we discuss?", min_score=0).raise_for_status().json()
    assert result["status"] == "answered"
    assert result["citations"][0]["quote"] == model.quote


def test_wrong_script_recovery_respects_aap_and_is_still_checked(chat):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", "I'm anxious"), ("Sara", "I hear you.")], dated=True)
    saved = save(c, pid, cid)
    save(c, pid, cid, habits={**saved["habits"], "address": "aap", "comfort": "offer_support"})
    model.kind, model.intent, model.language = "conversation", "listen", "roman_urdu"
    model.social_answer = "Tum ka mood kya hai?"
    result = send(c, pid, "Ghabrahat hai").raise_for_status().json()
    assert "batayein" in result["answer"] and "tum" not in result["answer"]
    assert model.checks[-1]["answer"] == result["answer"]
    model.verify = lambda *_: {"verdict": "unsupported"}
    assert send(c, pid, "Ghabrahat hai").status_code == 502


@pytest.mark.parametrize("language,previous,message,role", [
    ("roman_urdu", "Mechanic ki job ka interview hai.", "Mashq ke liye sawal poochho.", "Mechanic"),
    ("urdu", "مکینک کی نوکری کا انٹرویو ہے۔", "مشق کا سوال کرو۔", "مکینک"),
    ("english", "Kal mera carpenter ka interview hai.", "Can we practise uske liye? Ask me a question.", "Carpenter"),
])
def test_interview_recovery_stays_on_the_users_role_and_gets_verified(chat, language, previous, message, role):
    c, pid, model = chat
    model.language, model.kind, model.intent = language, "conversation", "continue"
    model.social_answer = "What speech did you give last year?"
    recent = [{"role": "user", "content": previous}, {"role": "assistant", "content": "Good luck!"}]
    reply = send(c, pid, message, recent_turns=recent).raise_for_status().json()
    assert role in reply["answer"] and reply["answer"].endswith(("?", "؟"))
    assert model.checks[-1]["answer"] == reply["answer"]
    assert model.checks[-1]["recent_social_turns"] == recent
    assert model.calls[-1]["practice_role"].casefold() == role.casefold()
    assert not reply["citations"] and not reply["follow_up_question"]
    assert "speech" not in reply["answer"]
    model.verify = lambda *_: {"verdict": "unsupported"}
    assert send(c, pid, message, recent_turns=recent).status_code == 502


def test_role_in_assistant_message_is_never_used_as_an_exercise_anchor(chat):
    c, pid, model = chat
    model.language, model.kind, model.intent = "roman_urdu", "conversation", "continue"
    model.social_answer = "Tum kis kaam ki mashq karna chahoge?"
    recent = [{"role": "assistant", "content": "Mechanic ki job ka interview hai."}]
    result = send(c, pid, "Mashq ke liye sawal karo", recent_turns=recent).raise_for_status().json()
    assert result["answer"] == model.social_answer
    assert "practice_role" not in model.calls[0]


@pytest.mark.parametrize("phrase", [
    "himaat karo", "himmat rakho", "tum kar loge", "tum karlo gy", "tum kar lo gay",
])
def test_informal_reassurance_spellings_are_reviewable(chat, phrase):
    c, pid, model = chat
    cid = upload(c, pid, [("Ali", "Kal test hai"), ("Sara", phrase),
                          ("Ali", "Dar lag raha hai"), ("Sara", phrase)], dated=True)
    preview = c.post(f"/profiles/{pid}/persona/preview", json={
        "conversation_id": cid, "user_speaker": "Ali", "target_speaker": "Sara",
    }).raise_for_status().json()
    assert preview["suggestions"]["comfort"] == "reassure"
    assert c.get(f"/profiles/{pid}/persona").json() is None


def test_informal_reassurance_does_not_override_aap_or_copy_a_shared_example(chat):
    c, pid, model = chat
    sample = "himaat karo, tum karlo gy"
    prompt = "Kal ka test mushkil hai"
    cid = upload(c, pid, [("Ali", prompt), ("Sara", sample)], dated=True)
    saved = save(c, pid, cid, share_reply_examples=True)
    model.kind, model.intent, model.language = "conversation", "listen", "roman_urdu"
    model.social_answer = sample
    result = send(c, pid, prompt).raise_for_status().json()
    assert result["answer"] != sample and result["answer"] == model.checks[-1]["answer"]
    assert "tum" in result["answer"]
    save(c, pid, cid, share_reply_examples=True, habits={**saved["habits"], "address": "aap"})
    formal = send(c, pid, prompt).raise_for_status().json()
    assert "aap" in formal["answer"] and "tum" not in formal["answer"]
