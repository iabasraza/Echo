"""One model call per message: the person's voice, related memories and live human dialogue."""

import random
import re
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api import SessionDependency, require_profile
from app.database import ChatSession, Participants
from app.dialogue import time_of_day_phrase, turn_cue
from app.llm import LLMError, LLMProvider
from app.memory import echo_memory
from app.observability import work
from app.retrieval import IndexRequired, RetrievalService, RetrievalUnavailable
from app.sessions import (
    SourceMessage,
    load_history,
    persist_assistant_turn,
    persist_exchange,
    require_session,
    unanswered_assistant_streak,
)
from app.settings import ContextSettings
from app.voice import Exchange, Line, Transcript, day, language


router = APIRouter(tags=["Chat"])
PROMPTS = Path(__file__).parent / "prompts"
REPLY = (PROMPTS / "reply.txt").read_text()
INITIATE = (PROMPTS / "initiate.txt").read_text()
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


class InitiateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    profile_id: str = Field(min_length=1)
    session_id: str | None = None
    session_revision: int = Field(default=0, ge=0)
    kind: Literal["opener", "followup"] = "opener"
    manual: bool = False


class InitiateOutput(BaseModel):
    session_id: str
    session_title: str
    session_revision: int
    answer: str
    sources: list[SourceMessage]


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


def write_openers(items: list[str], target: str) -> str:
    if not items:
        return "(no recorded openers)"
    return "\n---\n".join(
        "\n".join(f"{target}: {line}" for line in block.splitlines() if line.strip())
        for block in items
    )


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


def clean_reply(raw: str, target: str) -> str:
    cleaned_lines = []
    prefix = re.compile(r"^\s*" + re.escape(target) + r"\s*:\s*", flags=re.I)
    for line in raw.strip().splitlines():
        stripped = prefix.sub("", line).strip()
        cleaned_lines.append(stripped)
    return "\n".join(cleaned_lines).strip()


class ChatService:
    def __init__(self, retrieval: RetrievalService, provider: LLMProvider,
                 context: ContextSettings | None = None):
        self.retrieval = retrieval
        self.provider = provider
        self.context = context or ContextSettings()

    def reply(self, body: ChatInput) -> dict:
        database = self.retrieval.database
        context = self.context
        with database.sessions() as session:
            history = load_history(session, body.profile_id, body.session_id, body.session_revision)
            people = session.get(Participants, body.profile_id)
            if people is None:
                raise HTTPException(409, "Choose who you want to talk to first.")
            transcript = Transcript.load(session, people.conversation_id, people.target_speaker)
            if context.echo_memory:
                recall_query = "\n".join([*(turn["content"][:300] for turn in history[-2:]), body.message])
                recent_limit = None if context.recent_turns == 16 else context.recent_turns
                talked = echo_memory(session, body.profile_id, body.session_id, len(history), recall_query,
                                     people.user_speaker, people.target_speaker, recent_limit=recent_limit)
            else:
                talked = "(turned off in settings)"

        # A short follow-up such as "and then?" only makes sense with the turns before it.
        queries = [body.message]
        if history:
            queries.append("\n".join(turn["content"][:300] for turn in history[-2:]) + "\n" + body.message)
        hits = self.retrieval.search(body.profile_id, people.conversation_id, queries, limit=30)
        memories = hits[:context.memory_passages]
        instructions = REPLY.format(
            target=people.target_speaker, user=people.user_speaker, today=day(datetime.now()),
            span=transcript.span, style=transcript.style,
            examples=write_examples(
                transcript.examples([key for ids in hits for key in ids], count=context.example_count)
            ),
            memories=write_memories(transcript, memories), talked=talked,
        )
        if stats := work.get():
            stats.provider_calls += 1
        # Small models follow situational turn coaching best right beside the latest message.
        spoken = language(body.message)
        coaching = turn_cue(history, body.message, people.user_speaker, people.target_speaker)
        note = (
            f"[Reply as {people.target_speaker}. "
            + (f"Write every sentence in {spoken}. " if spoken else "")
            + f"{coaching} "
            + f"If this asks whether you are real, say you are an AI version of {people.target_speaker}.]"
        )
        answer = clean_reply(
            self.provider.reply(instructions, history + [{"role": "user", "content": f"{body.message}\n\n{note}"}]),
            people.target_speaker,
        )
        if not answer:
            raise LLMError(502, "The model returned an empty reply. Send your message again.")

        lines = [transcript.lines[transcript.position[key]]
                 for key in dict.fromkeys(key for ids in memories for key in ids) if key in transcript.position]
        sources = [SourceMessage(message_id=line.id, speaker=line.speaker, timestamp=line.timestamp, quote=line.text[:500])
                   for line in lines]
        revision = persist_exchange(database, body.session_id, body.session_revision, body.message,
                                    answer, sources, self.provider.model)
        return {"answer": answer, "sources": sources, "session_revision": revision}

    def initiate(self, body: InitiateInput) -> dict:
        """Start a conversation unprompted or send a natural follow-up after a quiet pause."""
        database = self.retrieval.database
        context = self.context
        with database.sessions() as session:
            people = session.get(Participants, body.profile_id)
            if people is None:
                raise HTTPException(409, "Choose who you want to talk to first.")
            history: list[dict] = []
            session_title = "New chat"
            if body.session_id:
                existing = require_session(session, body.profile_id, body.session_id)
                session_title = existing.title
                history = load_history(session, body.profile_id, body.session_id, body.session_revision)
                if body.kind == "followup" and not body.manual:
                    # Respectful back-off: never spam multiple unanswered follow-ups in a row.
                    if unanswered_assistant_streak(session, body.session_id) >= 2:
                        raise HTTPException(409, "Already sent a follow-up; waiting for user reply.")
            elif body.kind == "followup":
                raise HTTPException(422, "A follow-up requires an active session_id.")

            transcript = Transcript.load(session, people.conversation_id, people.target_speaker)
            if context.echo_memory:
                seed_query = history[-1]["content"][:300] if history else people.target_speaker
                recent_limit = None if context.recent_turns == 16 else context.recent_turns
                talked = echo_memory(session, body.profile_id, body.session_id or "", len(history), seed_query,
                                     people.user_speaker, people.target_speaker, recent_limit=recent_limit)
            else:
                talked = "(turned off in settings)"

        # Seed memory search from recent chats or a varied slice of the transcript so openers stay fresh.
        seed_queries: list[str] = []
        if history:
            seed_queries.append("\n".join(turn["content"][:300] for turn in history[-2:]))
        elif talked not in ("(nothing yet)", "(turned off in settings)"):
            seed_queries.append(talked[-400:])
        if transcript.lines:
            sample_line = random.choice(transcript.lines)
            seed_queries.append(sample_line.text[:240] or people.target_speaker)
        hits = self.retrieval.search(
            body.profile_id, people.conversation_id, seed_queries or [people.target_speaker], limit=20,
        )
        memories = hits[:context.memory_passages]
        now = datetime.now()
        spoken_pref = (
            (language(history[-1]["content"]) if history else None)
            or transcript.dominant_language
        )
        instructions = INITIATE.format(
            target=people.target_speaker,
            user=people.user_speaker,
            today=day(now),
            time_of_day=time_of_day_phrase(now),
            span=transcript.span,
            language=spoken_pref,
            style=transcript.style,
            openers=write_openers(transcript.openers(), people.target_speaker),
            memories=write_memories(transcript, memories),
            talked=talked,
        )
        if stats := work.get():
            stats.provider_calls += 1

        if body.kind == "followup" and history:
            cue = (
                f"[{people.user_speaker} went quiet for a bit after the last exchange. "
                f"Send ONE short, natural follow-up text as {people.target_speaker} in {spoken_pref} — "
                f"add a quick extra thought on what you were just talking about, playfully nudge {people.user_speaker}, "
                f"or pivot to something you forgot to ask. Never sound annoyed or robotic.]"
            )
            prompt_messages = history + [{"role": "user", "content": cue}]
        else:
            cue = (
                f"[Start a brand-new chat with {people.user_speaker} right now as {people.target_speaker} in {spoken_pref}. "
                f"If RECENT CHATS has an open topic or upcoming event, check in on it naturally; otherwise open casually "
                f"in {people.target_speaker}'s style with a thought from your day or a shared topic and ask {people.user_speaker} "
                f"something engaging.]"
            )
            prompt_messages = [{"role": "user", "content": cue}]

        answer = clean_reply(self.provider.reply(instructions, prompt_messages), people.target_speaker)
        if not answer:
            raise LLMError(502, "The model returned an empty message.")

        lines = [transcript.lines[transcript.position[key]]
                 for key in dict.fromkeys(key for ids in memories for key in ids) if key in transcript.position]
        sources = [SourceMessage(message_id=line.id, speaker=line.speaker, timestamp=line.timestamp, quote=line.text[:500])
                   for line in lines]

        session_id = body.session_id
        revision = body.session_revision
        if not session_id:
            with database.sessions.begin() as session:
                created = ChatSession(profile_id=body.profile_id, title="New chat")
                session.add(created)
                session.flush()
                session_id = created.id
                session_title = created.title
            revision = 0

        new_revision = persist_assistant_turn(
            database, session_id, revision, answer, sources, self.provider.model,
        )
        return {
            "session_id": session_id,
            "session_title": session_title,
            "session_revision": new_revision,
            "answer": answer,
            "sources": sources,
        }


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


@router.post("/chat/initiate", response_model=InitiateOutput)
def initiate_chat(body: InitiateInput, request: Request, session: SessionDependency):
    require_profile(session, body.profile_id)
    try:
        return request.app.state.chat.initiate(body)
    except IndexRequired as error:
        raise HTTPException(409, str(error)) from error
    except RetrievalUnavailable as error:
        raise HTTPException(503, str(error)) from error
    except LLMError as error:
        headers = {"Retry-After": error.retry_after} if error.retry_after else None
        raise HTTPException(error.status_code, str(error), headers=headers) from error
