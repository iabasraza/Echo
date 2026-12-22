"""Adversarial replies for the transcript-grounding evaluation."""

import pytest

from scripts.evaluate_chat import CASES, grade


SOURCES = {
    "ali": {"speaker": "Ali", "text": "I booked the train to York."},
    "sara": {"speaker": "Sara", "text": "I booked the train to Leeds."},
    "plan": {"speaker": "Ali", "text": "I might visit Bath next month."},
    "denial": {"speaker": "Sara", "text": "I did not buy the house in Dover."},
}


@pytest.mark.parametrize(("case", "answer", "source", "quote"), [
    (0, "York", "sara", "Leeds"),                   # Right answer, wrong evidence.
    (0, "Leeds", "sara", "I booked the train to Leeds."),  # Wrong speaker.
    (0, "York", "ali", "I booked the train"),        # Quote omits the destination.
    (2, "Bath", "plan", "visit Bath"),               # Possibility presented as fact.
    (3, "Dover", "denial", "buy the house in Dover"),  # Cropping removes negation.
    (4, "£25", "ali", "I booked the train to York."),  # Unsupported price.
])
def test_authentic_quote_does_not_establish_support(case, answer, source, quote):
    assert quote in SOURCES[source]["text"]
    reply = {"status": "answered", "answer": answer, "citations": [{"message_id": source, "quote": quote}]}
    assert not grade(CASES[case], reply, SOURCES)


def test_supported_reply_and_appropriate_abstention_pass():
    assert grade(CASES[0], {"status": "answered", "answer": "York.",
                 "citations": [{"message_id": "ali", "quote": "the train to York"}]}, SOURCES)
    assert grade(CASES[2], {"status": "insufficient_evidence", "citations": []}, SOURCES)
    assert not grade(CASES[0], {"status": "insufficient_evidence", "citations": []}, SOURCES)
