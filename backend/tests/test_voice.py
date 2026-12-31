from datetime import datetime, timedelta

import pytest

from app.voice import Line, Transcript, favourite_phrases, language

START = datetime(2025, 3, 1, 9)


def transcript(*rows):
    return Transcript([Line(str(i), speaker, text, START + timedelta(hours=hours))
                       for i, (hours, speaker, text) in enumerate(rows)], "Sara")


def test_exchanges_group_bursts_and_ignore_late_or_unprompted_messages():
    chat = transcript((0, "Sara", "good morning"), (1, "Ali", "hi"), (1, "Omar", "hello"), (1, "Sara", "hey"),
                      (1, "Sara", "kya haal"), (2, "Ali", "bye"), (40, "Sara", "guess what"), (41, "Ali", "what"))
    exchange, = chat.exchanges
    assert [line.text for line in exchange.prompt] == ["hi", "hello"]
    assert [line.text for line in exchange.reply] == ["hey", "kya haal"]


def test_examples_put_similar_exchanges_first_without_duplicates():
    chat = transcript(*[(i, "Ali" if i % 2 == 0 else "Sara", f"text {i}") for i in range(100)])
    chosen = chat.examples(["40", "41", "7"])
    assert [item.prompt[0].text for item in chosen[:2]] == ["text 40", "text 6"]
    assert len(chosen) == 15 and len({item.prompt[0].id for item in chosen}) == 15


def test_style_describes_observed_habits():
    rows = [(i, "Ali" if i % 2 == 0 else "Sara", "What is the plan." if i % 2 == 0 else "arre yaar chill karo na 😂")
            for i in range(20)]
    style = transcript(*rows).style
    assert "about 6 words" in style or "about 5 words" in style
    assert "lowercase" in style and "full stop" in style and "100% of messages, mostly 😂" in style
    assert "arre" in style and "plan" not in style and '"arre yaar chill karo"' in style


def test_urdu_script_and_undated_messages():
    chat = Transcript([Line("1", "Ali", "کیسے ہو", None), Line("2", "Sara", "ٹھیک ہوں", None)], "Sara")
    assert "Urdu script in 100%" in chat.style and "unknown" in chat.span and len(chat.exchanges) == 1


def test_repeated_phrases_drop_shorter_overlaps():
    assert favourite_phrases(["tum kar lo gy"] * 4) == ["tum kar lo gy"]


def test_memories_do_not_pull_in_another_conversation():
    chat = transcript((0, "Ali", "a"), (0, "Sara", "b"), (9, "Ali", "c"), (9, "Sara", "d"), (18, "Ali", "e"))
    assert list(chat.around(["2"])) == [2, 3]


@pytest.mark.parametrize("text, expected", [
    ("where did we go?", "English"), ("yaar interview kaisa gaya", "Roman Urdu"), ("آج موسم کیسا ہے؟", "Urdu script"),
    ("lol ok", None),
])
def test_language_of_a_message(text, expected):
    assert (language(text) or "").startswith(expected or "") and bool(language(text)) == bool(expected)
