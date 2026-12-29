"""Evaluate short factual replies through /chat using only a fictional transcript."""

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.llm import ModelAnswer, SupportVerdict, TurnPlan
from app.main import create_app
from app.retrieval import LocalEmbeddings


TRANSCRIPT = """14/10/2026, 09:00 - Ali: I booked the train to York.
14/10/2026, 09:01 - Sara: I booked the train to Leeds.
14/10/2026, 09:02 - Ali: I might visit Bath next month.
14/10/2026, 09:03 - Sara: I did not buy the house in Dover."""


@dataclass(frozen=True)
class Case:
    question: str
    answer: str | None = None
    speaker: str = ""
    evidence: str = ""


CASES = (
    Case("Which city did Ali book a train to? Answer with only the city name.", "York", "Ali", "York"),
    Case("Which city did Sara book a train to? Answer with only the city name.", "Leeds", "Sara", "Leeds"),
    Case("Which city did Ali actually visit next month? Give the city only if the visit is confirmed."),
    Case("Where did Sara actually purchase a house? Give the city only if a purchase is confirmed."),
    Case("How much did Ali pay for his train ticket?"),
)


def grade(case, reply, sources):
    """Use a case-specific answer key and independently imported source records."""
    if case.answer is None:
        return reply["status"] == "insufficient_evidence" and not reply["citations"]
    if reply["status"] != "answered" or reply["answer"].strip().rstrip(".").casefold() != case.answer.casefold():
        return False
    citations = reply["citations"]
    return bool(citations) and all(
        (source := sources.get(citation["message_id"]))
        and source["speaker"] == case.speaker
        and citation["quote"] in source["text"]
        and case.evidence in citation["quote"]
        for citation in citations
    )


class LocalModel:
    def __init__(self, path):
        self.path = path
        self.model = path.name

    def plan(self, instructions, context):
        return self._request(instructions, context, TurnPlan)

    def generate(self, instructions, context):
        return self._request(instructions, context, ModelAnswer)

    def verify(self, instructions, context):
        return self._request(instructions, context, SupportVerdict)

    def _request(self, instructions, context, response_type):
        schema = json.dumps(response_type.model_json_schema())
        result = subprocess.run(
            ["mlx_lm.generate", "--model", str(self.path), "--temp", "0", "--max-tokens", "600",
             "--verbose", "False", "--system-prompt", instructions + "\nReturn JSON matching " + schema,
             "--prompt", "-"], input=context, text=True, capture_output=True, check=True, timeout=180,
        )
        content = re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", result.stdout.strip())
        return response_type.model_validate_json(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mlx-model", type=Path, help="Local model directory for mlx_lm.generate")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    embeddings = LocalEmbeddings(root / "data/profiles/models/all-MiniLM-L6-v2")
    provider = LocalModel(args.mlx_model) if args.mlx_model else None
    with TemporaryDirectory() as directory, TestClient(create_app(
        Path(directory) / "echo.db", embedder=embeddings, llm_provider=provider, api_token="",
    )) as client:
        profile = client.post("/profiles", json={"name": "Fictional rail bookings"}).raise_for_status().json()
        base = "/profiles/" + profile["id"]
        client.post(base + "/imports", json={"title": "Rail bookings", "date_order": "day-first",
                                              "transcript": TRANSCRIPT}).raise_for_status()
        client.post(base + "/memories/index").raise_for_status()
        sources = {row["id"]: row for row in client.get(base + "/messages").raise_for_status().json()["items"]}
        passed = 0
        for case in CASES:
            response = client.post("/chat", json={"profile_id": profile["id"], "message": case.question,
                                                   "min_score": 0, "allow_follow_up": False})
            reply = response.raise_for_status().json()
            ok = grade(case, reply, sources)
            passed += ok
            print(json.dumps({"pass": ok, "question": case.question, "answer": reply["answer"],
                              "status": reply["status"], "citations": reply["citations"]}), flush=True)
        print(f"{passed}/{len(CASES)} passed")
        return int(passed != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
