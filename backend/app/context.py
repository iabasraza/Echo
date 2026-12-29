"""Bounded conversation context and separately sourced recall material."""

import re
from dataclasses import dataclass

from sqlalchemy import select

from app.casual import day_question
from app.database import Conversation, DerivedArtifact, LiveMemory
from app.memory_search import select_memories
from app.retrieval import RetrievalService
from app.sessions import MemoryOutput, SessionContext


def bounded_history(raw_history: list[dict]) -> list[dict]:
    history = []
    remaining = 4000
    for turn in reversed(raw_history):
        if len(turn["content"]) > remaining:
            break
        history.append(turn)
        remaining -= len(turn["content"])
    history.reverse()
    return history


def split_message(message: str, recall_query: str | None) -> tuple[str, str]:
    """Only use original text, even if the planner paraphrased the question."""
    if recall_query:
        match = re.search(re.escape(recall_query), message, re.IGNORECASE)
        if match:
            other = (message[:match.start()] + " " + message[match.end():]).strip(" ,،")
            # Finish an Urdu day question cleanly. After an English clause
            # "aur" can be the only code-switching cue left in the social part.
            if day_question(other):
                other = re.sub(r"\s+(?:aur|اور)$", "", other, flags=re.I).rstrip(" ,،")
            if other:
                return other, match.group()
    return message, message


def previous_request(turns: list[dict]) -> str:
    """A user's words can narrow retrieval. Generated text cannot supply a query."""
    return next((turn["content"][:220] for turn in reversed(turns) if turn["role"] == "user"), "")


def retrieval_query(message: str, state: SessionContext | None, continuing: bool, history: list[dict]) -> str:
    topic = state.record.topic_query if state else previous_request(history)
    available = 220 - len(message) - 3
    if continuing and topic and available > 0:
        return topic[:available] + " | " + message
    return message


@dataclass
class Evidence:
    hits: list[dict]
    excerpts: list[dict]
    allowed: dict[str, list[str]]
    hints: list[dict]
    memories: list[LiveMemory]

    def output(self) -> dict:
        return {
            "context": self.hits, "summary_ids": [hint["id"] for hint in self.hints],
            "live_memory_context": [MemoryOutput.model_validate(item).model_dump() for item in self.memories],
        }

    def context(self) -> dict:
        return {
            "historical_excerpts": self.excerpts, "reviewed_summary_hints": self.hints,
            "live_memory": [{"memory_id": m.id, "text": m.content, "source": "live",
                             "source_turn_id": m.source_turn_id, "session_id": m.session_id} for m in self.memories],
        }


def collect_evidence(retrieval: RetrievalService, profile_id: str, query: str,
                     min_score: float, *, include_memories: bool) -> Evidence:
    with retrieval.database.sessions() as session:
        has_history = session.scalar(select(Conversation.id).where(Conversation.profile_id == profile_id).limit(1))
        candidates = select_memories(session, profile_id, query) if include_memories else []
    hits = retrieval.search(profile_id, query, limit=5, min_score=min_score)["items"] if has_history else []
    memories = []
    memory_budget = 4000
    for memory in candidates:
        if len(memory.content) > memory_budget:
            continue
        memories.append(memory)
        memory_budget -= len(memory.content)
    evidence = []
    allowed: dict[str, list[str]] = {}
    for hit in hits:
        sources = {message.id: message for message in hit["messages"]}
        for span in hit["spans"]:
            source = sources[span["message_id"]]
            text = source.text[span["start_char"]:span["end_char"]]
            allowed.setdefault(source.id, []).append(text)
            evidence.append({
                "message_id": source.id, "speaker": (source.speaker or "Unknown")[:80],
                "timestamp": source.timestamp.isoformat() if source.timestamp else None, "text": text,
                "start_char": span["start_char"], "end_char": span["end_char"],
            })
    hints = []
    with retrieval.database.sessions() as session:
        summaries = session.scalars(select(DerivedArtifact).where(
            DerivedArtifact.conversation_id.in_({hit["conversation_id"] for hit in hits}),
            DerivedArtifact.kind == "summary", DerivedArtifact.status.in_(["confirmed", "corrected"]),
        ).order_by(DerivedArtifact.id))
        for summary in summaries:
            if set(summary.source_message_ids).issubset(allowed):
                hints.append({"id": summary.id, "text": summary.content[:600], "status": summary.status})
                if len(hints) == 3:
                    break
    return Evidence(hits, evidence, allowed, hints, memories)
