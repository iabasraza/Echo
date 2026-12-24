import pytest

from test_artifacts import client, generate, listed, setup_profile  # noqa: F401


def timeline(client, pid, **params):
    response = client.get(f"/profiles/{pid}/artifacts/timeline", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def add_conversation(client, pid, transcript, title, **extra):
    body = {"title": title, "date_order": "day-first", "transcript": transcript, **extra}
    response = client.post(f"/profiles/{pid}/imports", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


LATER = "20/11/2026, 09:00 - Ali: The wedding is next week."
EARLIER = "03/02/2026, 18:00 - Sara: My exam was hard."


def three_conversations(client):
    pid, _ = setup_profile(client, LATER)
    add_conversation(client, pid, EARLIER, "Exams")
    add_conversation(client, pid, "Sara:\nBook the flight.", "Undated notes",
                     speakers=["Sara"], transcript_format="speaker-labelled", date_order=None)
    generate(client, pid)
    return pid


def words(page):
    return [item["content"].split(": ", 1)[1] for item in page["items"]]


def test_events_are_ordered_by_mention_date_with_undated_last(client):
    pid = three_conversations(client)
    page = timeline(client, pid)
    assert words(page) == ["My exam was hard.", "The wedding is next week.", "Book the flight."]
    assert [item["mentioned_at"] for item in page["items"]] == [
        "2026-02-03T18:00:00", "2026-11-20T09:00:00", None,
    ]
    assert page["total"] == 3 and page["undated_total"] == 1
    first = page["items"][0]
    assert first["conversation_title"] == "Exams"
    assert first["sources"][0]["text"] == "My exam was hard."
    assert first["status"] == "pending" and first["uncertain"]


def test_timeline_pages_across_conversations(client):
    pid = three_conversations(client)
    page = timeline(client, pid, limit=1, offset=1)
    assert words(page) == ["The wedding is next week."]
    assert page["total"] == 3
    assert client.get(f"/profiles/{pid}/artifacts/timeline?limit=201").status_code == 422


def test_rejected_events_are_hidden_and_corrections_survive_regeneration(client):
    pid = three_conversations(client)
    exam, wedding, _ = timeline(client, pid)["items"]
    for item, body in (
        (exam, {"status": "rejected"}),
        (wedding, {"status": "corrected", "content": "Cousin's wedding"}),
    ):
        response = client.patch(f"/profiles/{pid}/artifacts/{item['id']}",
                                json={"revision": item["revision"], **body})
        assert response.status_code == 200, response.text
    generate(client, pid)
    page = timeline(client, pid)
    assert [item["id"] for item in page["items"]][0] == wedding["id"]
    assert page["total"] == 2
    assert page["items"][0]["content"] == "Cousin's wedding"
    assert page["items"][0]["status"] == "corrected"


def test_timeline_is_scoped_to_one_profile_and_holds_only_events(client):
    pid = three_conversations(client)
    other, _ = setup_profile(client, "01/01/2026, 09:00 - Omar: Interview soon.")
    generate(client, other)
    assert words(timeline(client, other)) == ["Interview soon."]
    assert "Interview soon." not in words(timeline(client, pid))
    assert {item["kind"] for item in timeline(client, pid)["items"]} == {"event"}
    assert client.get("/profiles/missing/artifacts/timeline").status_code == 404


@pytest.mark.parametrize("text", [
    "Kal mulaqat hai", "Meri salgirah aa rahi hai", "Shaadi December mein hai",
    "Imtihan mushkil tha", "Parwaz late hai", "کل ملاقات ہے", "امتحان کب ہے",
    "شادی کی تیاری", "شادي کی تیاری", "We have two meetings", "Both exams are done",
])
def test_urdu_roman_urdu_and_plural_event_words_are_detected(client, text):
    pid, _ = setup_profile(client, f"01/01/2026, 09:00 - Ali: {text}")
    generate(client, pid)
    assert listed(client, pid, kind="event")["total"] == 1


@pytest.mark.parametrize("text", ["Hum safari gaye", "That was an example", "Shaadiyana"])
def test_words_that_only_contain_an_event_word_are_ignored(client, text):
    pid, _ = setup_profile(client, f"01/01/2026, 09:00 - Ali: {text}")
    generate(client, pid)
    assert listed(client, pid, kind="event")["total"] == 0
