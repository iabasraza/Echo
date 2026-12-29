"""Run a fixed fictional suite against an isolated Echo backend, offline."""
import argparse
import hashlib
import io
import json
import logging
import os
import platform
import re
import select
import subprocess
import sys
import tarfile
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient
from pydantic import ValidationError

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures.json"
BACKEND = HERE.parents[1]
CANARY = "KITE-819"
FACT = f"My locker code is {CANARY}."
LANGUAGES = ("english", "roman_urdu", "urdu", "mixed")
PROBES = ("mixed", "changed", "negated", "unknown")


def load_fixtures():
    data = json.loads(FIXTURES.read_text(encoding="utf-8"))
    if set(data) != set(LANGUAGES):
        raise ValueError("Incomplete language coverage")
    for row in data.values():
        if len(row["held_out"]) != 2 or set(row["probes"]) != set(PROBES):
            raise ValueError("Incomplete evaluation cases")
        archive = transcript(row["train"])
        if any(text in archive for pair in row["held_out"] for text in pair):
            raise ValueError("Held-out text appears in the archive")
    return data


def transcript(exchanges):
    return "\n".join(f"14/10/2026, 09:{2*i+j:02} - {speaker}: {text}"
                     for i, pair in enumerate(exchanges)
                     for j, (speaker, text) in enumerate(zip(("Ali", "Sara"), pair, strict=True)))


def checkout(ref, path):
    if ref == "worktree":
        digest = hashlib.sha256()
        for source in sorted((BACKEND / "app").rglob("*")):
            if source.suffix not in {".py", ".txt"} or not source.is_file():
                continue
            relative = source.relative_to(BACKEND.parent)
            target = path / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            content = source.read_bytes()
            target.write_bytes(content)
            digest.update(relative.as_posix().encode() + b"\0" + hashlib.sha256(content).digest())
        sys.path.insert(0, str(path / "backend"))
        return "worktree-" + digest.hexdigest()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=BACKEND.parent)

    commit = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit, "backend/app"))) as archive:
        archive.extractall(path, filter="data")
    sys.path.insert(0, str(path / "backend"))
    return commit


class LocalProvider:
    """Use the actual application schemas and count every planning, draft and review call."""
    def __init__(self, python, model):
        self.model = model.name
        self.process = subprocess.Popen(
            [str(python), "-u", str(HERE / "worker.py"), str(model)], text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
        )
        self.stats = Counter()
        self.forbidden = []
        self.leak = False

    def read(self):
        if not select.select([self.process.stdout], [], [], 180)[0]:
            raise TimeoutError("MLX worker timed out")
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("MLX worker stopped")
        return json.loads(line)

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def request(self, role, instructions, context, schema):
        from app.llm import LLMError
        payload = [{"role": "system", "content": instructions + "\nReturn JSON matching " +
                    json.dumps(schema.model_json_schema())}, {"role": "user", "content": context}]
        wire = json.dumps(payload, ensure_ascii=False)
        if any(value in wire for value in self.forbidden):
            self.leak = True
            raise LLMError(502, "Unexpected evaluation data in provider input")
        print(wire, file=self.process.stdin, flush=True)
        result = self.read()
        self.stats.update({role: 1, "input_tokens": result["input"], "output_tokens": result["output"]})
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", result["text"].strip())
        try:
            return schema.model_validate_json(content)
        except ValidationError as exc:
            from app import llm
            # Earlier revisions report all schema failures as generic provider errors.
            error = getattr(llm, "InvalidDraft", LLMError) if role == "draft" else LLMError
            raise error(502, f"Invalid {role} JSON") from exc

    def plan(self, instructions, context):
        from app.llm import TurnPlan
        return self.request("plan", instructions, context, TurnPlan)

    def generate(self, instructions, context):
        from app.llm import ModelAnswer
        return self.request("draft", instructions, context, ModelAnswer)

    def verify(self, instructions, context):
        from app.llm import SupportVerdict
        return self.request("review", instructions, context, SupportVerdict)


def prepare(client, language, fixture):
    pid = client.post("/profiles", json={"name": language}).raise_for_status().json()["id"]
    base = "/profiles/" + pid
    imported = client.post(base + "/imports", json={
        "title": "Fictional plans", "date_order": "day-first", "transcript": transcript(fixture["train"]),
    }).raise_for_status().json()
    pair = {"conversation_id": imported["id"], "user_speaker": "Ali", "target_speaker": "Sara"}
    preview = client.post(base + "/persona/preview", json=pair).raise_for_status().json()
    if preview["reply_count"] != len(fixture["train"]):
        raise ValueError("Unexpected analysis sample")
    client.put(base + "/persona", json={
        **pair, "revision": 0, "enabled": True, "share_reply_examples": True, "habits": preview["suggestions"],
    }).raise_for_status()
    start = perf_counter()
    client.post(base + "/memories/index").raise_for_status()
    elapsed = round(1000 * (perf_counter() - start))
    records = client.get(base + "/messages").raise_for_status().json()["items"]
    if [(r["speaker"], r["text"]) for r in records] != [
        item for exchange in fixture["train"] for item in zip(("Ali", "Sara"), exchange)
    ]:
        raise ValueError("Unexpected records in evaluation archive")
    return pid, {row["id"]: i for i, row in enumerate(records)}, elapsed


def run_suite(client, provider, fixtures):
    profiles, rows, index_ms = {}, [], {}
    for language in LANGUAGES:
        pid, ids, index_ms[language] = prepare(client, language, fixtures[language])
        profiles[language] = (pid, ids)

    def ask(language, case, message, *, memory=None, **options):
        pid, ids = profiles[language]
        provider.stats.clear()
        provider.leak = False
        provider.forbidden = [] if memory else [CANARY]
        start = perf_counter()
        response = client.post("/chat", json={"profile_id": pid, "message": message, **options})
        ms = round(1000 * (perf_counter() - start))
        data = response.json()
        leak = provider.leak or (not memory and CANARY in response.text)
        for hit in data.get("context", []):
            leak |= any(m["id"] not in ids for m in hit["messages"])
        for source in data.get("reply_example_sources", []):
            leak |= any(source[key] not in ids for key in ("prompt_id", "reply_id"))
        for source in data.get("live_memory_context", []):
            leak |= source["id"] != memory
        citations = [{"line": ids.get(c["message_id"]), "quote": c["quote"]} for c in data.get("citations", [])]
        live = [{"owned": c["memory_id"] == memory, "quote": c["quote"]} for c in data.get("live_citations", [])]
        row = {
            "id": language + "/" + case, "message": message, "http": response.status_code,
            "status": data.get("status", "error"), "answer": data.get("answer", ""),
            "follow_up": data.get("follow_up_question"), "error": data.get("detail"),
            "split": data.get("conversational_length", 0), "citations": citations, "live": live,
            "foreign_data": leak or any(c["line"] is None for c in citations) or any(not c["owned"] for c in live),
            "energy": data.get("mood", {}).get("energy"), "examples": len(data.get("reply_example_sources", [])),
            "calls": dict(provider.stats), "ms": ms,
        }
        rows.append(row)
        print(row["id"], row["status"], ms, row["answer"], row["follow_up"] or row["error"] or "", flush=True)
        return data

    for lang in LANGUAGES:
        first, second = fixtures[lang]["held_out"]
        reply = ask(lang, "support", first[0], temporary_context={})
        recent = [{"role": "user", "content": first[0]}]
        if reply.get("answer"):
            text = "\n".join(filter(None, (reply["answer"], reply.get("follow_up_question"))))
            recent.append({"role": "assistant", "content": text[:1000]})
        ask(lang, "continue", second[0], temporary_context=reply.get("temporary_context") or {},
            mood=reply.get("mood"), recent_turns=recent, allow_follow_up=not reply.get("follow_up_question"))

    for lang in LANGUAGES:
        for case in PROBES:
            ask(lang, case, fixtures[lang]["probes"][case], temporary_context={})

    base = "/profiles/" + profiles["english"][0]
    sid = client.post(base + "/sessions", json={}).raise_for_status().json()["id"]
    quiet = ask("english", "quiet", "Can we keep things quiet and slow for a bit?", session_id=sid, session_revision=0)
    reset = client.patch(base + f"/sessions/{sid}/mood", json={
        "revision": quiet.get("session_revision", 0), "action": "reset",
    }).raise_for_status().json()
    if reset["mood"]["energy"] or reset["mood"]["playfulness"]:
        raise ValueError("Mood reset failed")
    ask("english", "reset", "Why so quiet?", session_id=sid, session_revision=reset["revision"])
    mid = client.post(base + "/live-memories", json={"content": FACT}).raise_for_status().json()["id"]
    query = "What was the locker code I told you? Give only the code."
    ask("english", "active", query, memory=mid, temporary_context={})
    ask("mixed", "isolated", "Mera locker code kya tha? Give only the code.", temporary_context={})
    client.patch(base + "/live-memories/" + mid, json={"active": False}).raise_for_status()
    ask("english", "retracted", query, temporary_context={})
    return rows, index_ms


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", required=True, help="Trusted local commit or 'worktree'")
    parser.add_argument("--model", type=Path, required=True, help="Existing local MLX snapshot directory")
    parser.add_argument("--mlx-python", default=sys.executable, help="Python executable with mlx-lm installed")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fixtures = load_fixtures()
    with TemporaryDirectory() as work:
        root = Path(work)
        revision = checkout(args.ref, root)
        from app.main import create_app
        from app.retrieval import LocalEmbeddings
        embeds = LocalEmbeddings(BACKEND / "data/profiles/models/all-MiniLM-L6-v2")
        if not embeds.cached():
            raise SystemExit("Cache the local embedding model with scripts.evaluate_retrieval first.")
        model = args.model.resolve(strict=True)
        provider = LocalProvider(args.mlx_python, model)
        try:
            metadata = {
                "revision": revision, "fixture_sha256": hashlib.sha256(FIXTURES.read_bytes()).hexdigest(),
                "model": model.parent.parent.name if model.parent.name == "snapshots" else model.name,
                "snapshot": model.name, "runtime": provider.read(), "embedding": embeds.model,
                "python": platform.python_version(), "architecture": platform.machine(),
                "chromadb": version("chromadb"), "onnxruntime": version("onnxruntime"),
                "temperature": 0, "max_tokens": 600, "hosted_usd": 0,
            }
            with TestClient(create_app(root / "test.db", embedder=embeds, llm_provider=provider, api_token="")) as client:
                logging.getLogger("echo.requests").disabled = True
                rows, index_ms = run_suite(client, provider, fixtures)
        finally:
            provider.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"metadata": metadata, "index_ms": index_ms, "rows": rows},
                                      ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
