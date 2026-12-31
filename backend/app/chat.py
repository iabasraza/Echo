"""One model call per message: the person's voice, related memories and the current chat."""

import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api import SessionDependency, require_profile
from app.database import Participants
from app.llm import LLMError, LLMProvider
from app.observability import work
from app.retrieval import IndexRequired, RetrievalService, RetrievalUnavailable
from app.sessions import SourceMessage, load_history, persist_exchange
from app.voice import Exchange, Line, Transcript, day, language


router = APIRouter(tags=["Chat"])
REPLY = (Path(__file__).parent / "prompts/reply.txt").read_text()
MEMORY_PASSAGES = 6
MEMORY_CHARS = 5000
EXAMPLE_CHARS = 4000


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    profile_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    session_revision: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=2000)


class ChatOutput(BaseModel):
    answer: str
    sources: list[SourceMessage]
    session_revision: int


def write_lines(lines) -> str:
    return "\n".join(f"{line.speaker}: {line.text[:500]}" for line in lines)


def write_examples(items: list[Exchange]) -> str:
    parts, remaining = [], EXAMPLE_CHARS
    for item in items:
        part = write_lines(item.prompt[-2:] + item.reply)
        if len(part) <= remaining:
            parts.append(part)
            remaining -= len(part)
    return "\n---\n".join(parts) or "(no examples)"


def write_memories(transcript: Transcript, hits: list[list[str]]) -> str:
    """Join overlapping passages and keep them in the order they happened."""
    chosen: set[int] = set()
    used = 0
    for ids in hits:
        window = [i for i in transcript.around(ids) if i not in chosen]
        size = sum(min(500, len(transcript.lines[i].text)) for i in window)
        if used + size > MEMORY_CHARS:
            continue
        used += size
        chosen.update(window)
    parts: list[str] = []
    previous: Line | None = None
    for i in sorted(chosen):
        line = transcript.lines[i]
        date = day(line.timestamp) if line.timestamp else "date unknown"
        if i - 1 not in chosen or previous is None or previous.timestamp and line.timestamp and (
                previous.timestamp.date() != line.timestamp.date()):
            parts.append(f"[{date}]")
        parts.append(write_lines([line]))
        previous = line
    return "\n".join(parts) or "(nothing found)"


class ChatService:
    def __init__(self, retrieval: RetrievalService, provider: LLMProvider):
        self.retrieval = retrieval
        self.provider = provider

    def reply(self, body: ChatInput) -> dict:
        database = self.retrieval.database
        with database.sessions() as session:
            history = load_history(session, body.profile_id, body.session_id, body.session_revision)
            people = session.get(Participants, body.profile_id)
            if people is None:
                raise HTTPException(409, "Choose who you want to talk to first.")
            transcript = Transcript.load(session, people.conversation_id, people.target_speaker)

        # A short follow-up such as "and then?" only makes sense with the turns before it.
        queries = [body.message]
        if history:
            queries.append("\n".join(turn["content"][:300] for turn in history[-2:]) + "\n" + body.message)
        hits = self.retrieval.search(body.profile_id, people.conversation_id, queries, limit=30)
        memories = hits[:MEMORY_PASSAGES]
        instructions = REPLY.format(
            target=people.target_speaker, user=people.user_speaker, today=day(datetime.now()),
            span=transcript.span, style=transcript.style,
            examples=write_examples(transcript.examples([key for ids in hits for key in ids])),
            memories=write_memories(transcript, memories),
        )
        if stats := work.get():
            stats.provider_calls += 1
        # Small models follow a rule best when it sits next to the message. The note is never saved.
        spoken = language(body.message)
        note = f"[Reply as {people.target_speaker}. " + (f"Write every sentence in {spoken}. " if spoken else "") + (
            f"If this asks whether you are real, say you are an AI version of {people.target_speaker}.]")
        answer = self.provider.reply(instructions, history + [{"role": "user", "content": f"{body.message}\n\n{note}"}])
        # Some models still start with the speaker's name.
        answer = re.sub(r"^\s*" + re.escape(people.target_speaker) + r"\s*:\s*", "", answer).strip()
        if not answer:
            raise LLMError(502, "The model returned an empty reply. Send your message again.")

        lines = [transcript.lines[transcript.position[key]]
                 for key in dict.fromkeys(key for ids in memories for key in ids) if key in transcript.position]
        sources = [SourceMessage(message_id=line.id, speaker=line.speaker, timestamp=line.timestamp, quote=line.text[:500])
                   for line in lines]
        revision = persist_exchange(database, body.session_id, body.session_revision, body.message,
                                    answer, sources, self.provider.model)
        return {"answer": answer, "sources": sources, "session_revision": revision}


@router.post("/chat", response_model=ChatOutput)
def chat(body: ChatInput, request: Request, session: SessionDependency):
    require_profile(session, body.profile_id)
    try:
        return request.app.state.chat.reply(body)
    except IndexRequired as error:
        raise HTTPException(409, str(error)) from error
    except RetrievalUnavailable as error:
        raise HTTPException(503, str(error)) from error
    except LLMError as error:
        headers = {"Retry-After": error.retry_after} if error.retry_after else None
        raise HTTPException(error.status_code, str(error), headers=headers) from error
