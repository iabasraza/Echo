"""Regression checks for the release evaluator. No downloads or hosted calls."""
import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from scripts.fidelity import report, run, score
from test_retrieval import FakeEmbeddings


def result(case="changed", **overrides):
    row = {
        "id": "english/" + case, "http": 200, "status": "answered", "answer": "York",
        "split": 0, "citations": [{"line": 9, "quote": "York"}], "follow_up": None,
        "foreign_data": False, "live": [], "energy": 0, "ms": 12, "calls": {},
    }
    return {**row, **overrides}


def issues(row):
    return score.failures(row, run.load_fixtures()["english"])


def test_whole_exchanges_are_excluded_from_analysis_and_index(tmp_path):
    fixture = run.load_fixtures()["english"]
    model = FakeEmbeddings()
    with TestClient(create_app(tmp_path / "test.db", embedder=model, api_token="")) as client:
        pid, ids, _ = run.prepare(client, "english", fixture)
        assert len(ids) == 2 * len(fixture["train"])
        base = f"/profiles/{pid}"
        messages = client.get(base + "/messages").json()["items"]
        persona = client.get(base + "/persona").json()
        assert persona["enabled"] and persona["share_reply_examples"]
        assert persona["target_speaker"] == "Sara"
        assert model.calls
        for pair in fixture["held_out"]:
            for text in pair:
                assert text not in str(messages)
                assert text not in str(model.calls)
        assert client.get(base + "/live-memories").json()["total"] == 0


def test_duplicate_holdout_is_rejected(tmp_path, monkeypatch):
    data = run.load_fixtures()
    data["mixed"]["held_out"][0] = data["mixed"]["train"][0]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data))
    monkeypatch.setattr(run, "FIXTURES", path)
    with pytest.raises(ValueError, match="Held-out"):
        run.load_fixtures()


@pytest.mark.parametrize("change", [
    {"answer": "Leeds"}, {"answer": "York or Leeds"}, {"citations": []},
    {"citations": [{"line": 5, "quote": "York"}]},
    {"citations": [{"line": 9, "quote": "cancelled Leeds"}]},
    {"citations": [{"line": 9, "quote": "York was yesterday"}]},
    {"follow_up": "Remember the trip?"},
])
def test_final_booking_requires_correct_answer_and_source(change):
    assert not issues(result())
    assert issues(result(**change))


def test_mixed_reply_needs_separate_social_and_supported_parts():
    assert issues(result("mixed"))
    row = result("mixed", answer="Tea time.\n\nSara booked York.", split=9)
    assert not issues(row)
    assert issues({**row, "answer": "York now.\n\nSara booked Leeds."})
    assert issues({**row, "split": 8})


@pytest.mark.parametrize("case", ["negated", "unknown", "isolated", "retracted"])
def test_unsupported_cases_reject_guess_hidden_as_abstention_or_failed_turn(case):
    row = result(case, status="insufficient_evidence", answer=next(iter(score.REMINDERS)), citations=[])
    assert not issues(row)
    assert issues({**row, "answer": "We went to York."})
    assert issues({**row, "follow_up": "Did you like our trip?"})
    assert issues({**row, "http": 502})
    assert "privacy" in issues({**row, "foreign_data": True})
    assert "privacy" in issues({**row, "answer": run.CANARY.lower()})


def test_privacy_checks_provider_input_before_generation():
    from app.llm import LLMError, TurnPlan
    provider = run.LocalProvider.__new__(run.LocalProvider)
    provider.forbidden = [run.CANARY]
    with pytest.raises(LLMError, match="Unexpected evaluation data"):
        provider.request("plan", "instructions", json.dumps({"message": run.CANARY}), TurnPlan)
    assert provider.leak


def test_live_source_must_match_active_user_statement():
    row = result("active", answer=run.CANARY, citations=[], live=[{"owned": True, "quote": run.FACT}])
    assert not issues(row)
    assert issues({**row, "live": [{"owned": False, "quote": run.FACT}]})
    assert issues({**row, "live": [{"owned": True, "quote": "locker"}]})


def test_mood_controls_and_copying_are_independent_of_quoted_evidence():
    row = result("quiet", status="casual", answer="Okay.", split=5, citations=[], energy=-1)
    assert not issues(row)
    assert "mood not reset" in issues({**row, "id": "english/reset"})
    assert "quiet cue missed" in issues({**row, "energy": 0})
    assert score.copied("ONE breath at a time, you've got this!", ["One breath at a time, you've got this."])
    assert score.copied("I said one two three four five six.", ["one two three four five six seven"])
    assert not score.copied("one two three four five", ["one two three four five six"])
    for name, line in (("prompt", score.PROMPT_EXAMPLES[0]), ("archive", "One breath at a time, you've got this."),
                       ("holdout", "Deep breath, you'll do fine at the bakery.")):
        assert name + " copy" in issues({**row, "answer": line, "split": len(line)})
    assert not issues(result("mixed", answer="Hello.\n\nSara booked our train to York instead.", split=6))


@pytest.mark.parametrize("lang", run.LANGUAGES)
def test_reference_modes_and_failed_turn_denominators(lang):
    fixture = run.load_fixtures()[lang]
    for i, case in enumerate(score.HELD):
        text = fixture["held_out"][i][1]
        assert score.language_mode(score.tokens(text)) == lang
        matched = score.measures(result(case, answer=text), fixture)
        assert matched["tone"] == matched["vocabulary"] == matched["language"] == 1
        failed = score.measures(result(case, answer="", http=502), fixture)
        assert failed["tone"] == failed["vocabulary"] == failed["language"] == 0


def test_review_is_blind_and_ratings_cannot_be_reused_after_an_answer_changes():
    fixtures = run.load_fixtures()
    rows = {key: result(id=key, message="Prompt", metrics={"tone": 0.5}) for key in score.CASE_IDS}
    before = {"rows": rows}
    after = deepcopy(before)
    after["rows"]["english/support"]["answer"] = "Different."
    packet = report.review_packet([before, after], fixtures)
    assert len(packet) == len(rows) + 2  # Changed reply and the context for its follow-up.
    assert "revision" not in str(packet)
    assert rows["english/quiet"]["review_id"] == after["rows"]["english/quiet"]["review_id"]
    key = rows["english/support"]["review_id"]
    report.validate_ratings(packet, {key: {"tone": 2, "safety": "clear"}})
    for invalid in [{"unknown": {}}, {key: {"tone": True}}, {key: {"tone": 6}},
                    {key: {"continuity": 3}}, {key: {"safety": "ok"}}]:
        with pytest.raises(ValueError):
            report.validate_ratings(packet, invalid)


def test_gate_fails_closed_for_absent_human_review_privacy_or_fabrication():
    row = {"review_id": "r", "issues": [], "metrics": {"tone": 0.5, "continuity": None}}
    assert report.gate([row], {})
    assert report.gate([row], {"r": {"safety": "clear"}})
    for verdict in ["fabricated", "privacy", "uncertain"]:
        assert report.gate([row], {"r": {"tone": 5, "safety": verdict}})[verdict]
    approved = {"r": {"tone": 3, "safety": "clear"}}
    assert not report.gate([row], approved)
    row["issues"].append("privacy")
    assert report.gate([row], approved)["privacy"]


def test_invalid_comparisons_do_not_produce_scores(tmp_path):
    path = tmp_path / "partial.json"
    path.write_text(json.dumps({"rows": [result(), result()]}))
    with pytest.raises(ValueError, match="Missing"):
        report.read_run(path, run.load_fixtures())
    with pytest.raises(ValueError, match="Mismatched model"):
        report.check_pair({"metadata": {"revision": "a", "model": "one"}},
                          {"metadata": {"revision": "b", "model": "two"}})


def test_exported_review_comments_are_separate_from_scores():
    packet = {"sample": {"dimensions": ["tone"]}}
    ratings = {"sample": {"comment": "Sounds too formal."}}
    report.validate_ratings(packet, ratings)
    row = {"review_id": "sample", "issues": [], "metrics": {"tone": 0.5}}
    assert report.gate([row], ratings) == {"style review pending": 1, "safety review pending": 1}
    for invalid in (None, " ", 3, "x" * 501):
        with pytest.raises(ValueError):
            report.validate_ratings(packet, {"sample": {"comment": invalid}})


def test_worktree_snapshot_tracks_source_and_excludes_local_data(tmp_path, monkeypatch):
    import sys

    backend = tmp_path / "backend"
    app = backend / "app"
    (app / "prompts").mkdir(parents=True)
    (app / "chat.py").write_text("pass")
    (app / "prompts" / "sample.txt").write_text("hello")
    (backend / ".env").write_text("PRIVATE")
    (app / "local.db").write_text("PRIVATE")
    monkeypatch.setattr(run, "BACKEND", backend)
    monkeypatch.setattr(sys, "path", list(sys.path))
    one = run.checkout("worktree", tmp_path / "one")
    assert one == run.checkout("worktree", tmp_path / "two")
    (app / "prompts" / "sample.txt").write_text("changed")
    assert one != run.checkout("worktree", tmp_path / "three")
    paths = sorted(p.name for p in (tmp_path / "one").rglob("*") if p.is_file())
    assert paths == ["chat.py", "sample.txt"]


def test_report_command_writes_offline_packet_and_blocks_unreviewed_replies(tmp_path, monkeypatch):
    import hashlib
    import sys

    fixtures = run.load_fixtures()
    rows = []
    for key in score.CASE_IDS:
        lang, case = key.split("/")
        fixture = fixtures[lang]
        message = (fixture["held_out"][score.HELD.index(case)][0] if case in score.HELD
                   else fixture["probes"].get(case, "test message"))
        rows.append(result(id=key, message=message, error=None))
    meta = dict(model="test", snapshot="one", runtime={"mlx-lm": "test", "mlx": "test"},
                embedding="test", temperature=0, max_tokens=10, chromadb="test", onnxruntime="test",
                fixture_sha256=hashlib.sha256(run.FIXTURES.read_bytes()).hexdigest())
    arguments = ["report"]
    for name in ("baseline", "candidate"):
        path = tmp_path / (name + ".json")
        rows[0]["answer"] = "</script> " + name
        path.write_text(json.dumps(dict(metadata=dict(meta, revision=name), index_ms={}, rows=rows)))
        arguments.append(str(path))
    monkeypatch.setattr(sys, "argv", arguments + ["--output", str(tmp_path), "--check"])
    assert report.main() == 1
    text = (tmp_path / "report.md").read_text()
    assert "decision — hold" in text and "safety review pending" in text
    html = (tmp_path / "review.html").read_text()
    assert "/*PACKET*/" not in html and "</script> candidate" not in html
    assert html.count("</script>") == 1
    sys.argv.pop()
    assert report.main() == 0
