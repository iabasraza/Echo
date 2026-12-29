"""Stable chat API and atomic orchestration of a conversation turn."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.api import SearchHit, SessionDependency, require_profile
from app.casual import practice_question
from app.claims import check_recall
from app.context import bounded_history, collect_evidence, previous_request, retrieval_query, split_message
from app.database import Database, PrivacyBoundary
from app.generation import generate, plan_turn, reminder
from app.grounding import ValueCheck
from app.llm import Citation, LiveCitation, LLMError, LLMProvider, ModelRefused, TurnPlan
from app.mood import Mood
from app.persona import AppliedPersona
from app.reply_examples import ExamplePreview, ExampleSource, find_examples
from app.retrieval import IndexRequired, RetrievalService, RetrievalUnavailable
from app.sessions import MemoryOutput, SessionContext, load_context, persist_exchange
from app.style import AppliedStyle
from app.voice import Voice


router = APIRouter(tags=["Grounded chat"])


class RecentTurn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class TemporaryContext(BaseModel):
    """Returned to the browser between turns. Never stored server-side."""
    model_config = ConfigDict(extra="forbid")
    memory_version: str | None = Field(default=None, max_length=40)
    previous_kind: Literal["conversation", "present", "mixed", "recall"] | None = None


def check_memory_version(database: Database, profile_id: str, expected: str | None) -> str:
    # A retraction in another tab invalidates older browser-held context, too.
    with database.sessions() as session:
        boundary = session.get(PrivacyBoundary, profile_id)
        version = boundary.cutoff.isoformat() if boundary else "initial"
    if expected is not None and expected != version:
        raise HTTPException(412, "Memory changed. Temporary context was cleared. Send your message again.")
    return version


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    profile_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=220)
    recent_turns: list[RecentTurn] = Field(default_factory=list, max_length=8)
    min_score: float = Field(default=0.3, ge=0, le=1)
    session_id: str | None = Field(default=None, min_length=1)
    session_revision: int | None = Field(default=None, ge=0)
    remember: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=220)]] = Field(default_factory=list, max_length=3)
    allow_follow_up: bool = True
    mood: Mood | None = None
    temporary_context: TemporaryContext | None = None

    @model_validator(mode="after")
    def validate_session_request(self):
        if (self.session_id is None) != (self.session_revision is None):
            raise ValueError("Supply both session_id and session_revision, or neither.")
        if self.session_id and self.temporary_context is not None:
            raise ValueError("Temporary context cannot be combined with a saved session.")
        if self.session_id and self.mood is not None:
            raise ValueError("Session mood is managed by the session mood endpoint.")
        if self.session_id and self.recent_turns:
            raise ValueError("Session history is loaded from storage; do not supply recent_turns.")
        if self.remember and (not self.session_id or any(fact not in self.message for fact in self.remember)):
            raise ValueError("Remember requests require a session and exact excerpts from the current message.")
        return self


class ChatOutput(BaseModel):
    answer: str
    temporary_context: TemporaryContext | None = None
    reply_examples: list[ExamplePreview] = Field(default_factory=list)
    mood: Mood
    conversational_length: int = 0
    status: Literal["casual", "answered", "insufficient_evidence", "refused", "memory_saved"]
    citations: list[Citation]
    context: list[SearchHit]
    summary_ids: list[str]
    reply_example_sources: list[ExampleSource] = Field(default_factory=list)
    history_trimmed: bool
    model: str | None
    live_citations: list[LiveCitation]
    live_memory_context: list[MemoryOutput]
    follow_up_question: str | None
    session_id: str | None = None
    session_revision: int | None = None
    topic: str | None = None
    saved_memory_ids: list[str] = Field(default_factory=list)
    retrieval_query: str
    style: AppliedStyle | None = None
    persona: AppliedPersona | None = None


def may_ask(body: ChatInput, state: SessionContext | None) -> bool:
    return body.allow_follow_up and (state is None or state.record.revision - state.record.last_follow_up_revision >= 2)


class ChatService:
    def __init__(self, retrieval: RetrievalService, provider: LLMProvider):
        self.retrieval = retrieval
        self.provider = provider

    def reply(self, body: ChatInput) -> dict:
        database = self.retrieval.database
        state = load_context(database, body.profile_id, body.session_id, body.session_revision) if body.session_id else None
        temporary = body.temporary_context
        previous_kind = state.previous_kind if state else None
        if temporary:
            version = check_memory_version(database, body.profile_id, temporary.memory_version)
            previous_kind = temporary.previous_kind
        raw = state.history if state else [turn.model_dump() for turn in body.recent_turns]
        history = bounded_history(raw)
        mood = state.mood if state else (body.mood or Mood()).recovered()
        output = {
            "mood": mood,
            "context": [], "summary_ids": [], "history_trimmed": len(history) != len(raw) or bool(state and state.trimmed),
            "model": None, "citations": [], "live_citations": [], "live_memory_context": [],
            "follow_up_question": None, "retrieval_query": body.message, "style": None,
        }
        plan = None
        topic = None
        if body.remember:
            output.update(answer="I've saved the information you explicitly asked me to remember as live memory.",
                          status="memory_saved")
        else:
            try:
                plan = plan_turn(self.provider, body.message, history, previous_kind)
                result = self.compose(body, state, plan, history, mood.respond(plan))
                output.update(result)
                if plan.kind in {"mixed", "recall"} and (plan.intent != "continue" or not state or not state.record.topic_query):
                    topic = output["retrieval_query"]
            except ModelRefused:
                plan = None
                output.update(answer="I can't help with that request.", status="refused", model=self.provider.model)
        if state:
            return persist_exchange(database, body.profile_id, state, body.message, output, body.remember,
                                    topic_query=topic, kind=plan.kind if plan else None, intent=plan.intent if plan else None)
        if temporary:
            check_memory_version(database, body.profile_id, version)
            output["temporary_context"] = TemporaryContext(
                memory_version=version, previous_kind=plan.kind if plan else None,
            )
        return output

    def compose(self, body: ChatInput, state: SessionContext | None, plan: TurnPlan, history: list[dict], mood: Mood) -> dict:
        with self.retrieval.database.sessions() as session:
            voice = Voice.load(session, body.profile_id, intent=plan.intent if plan.kind != "recall" else None)
        questions = state.questions if state else []
        earlier = questions + [turn["content"] for turn in history if turn["role"] == "assistant"] + [body.message]
        may_follow = may_ask(body, state) and plan.intent != "close"
        allowed = may_follow and plan.kind != "mixed"
        output = {"style": voice.style, "persona": voice.persona, "mood": mood}
        parts = []
        social_message = question = body.message
        if plan.kind == "mixed":
            social_message, question = split_message(body.message, plan.recall_query)
        # Rank evidence before selecting voice examples. If historical search
        # fails, propagate its error before generating any part of a mixed reply.
        sources = None
        if plan.kind in {"recall", "mixed"}:
            query = retrieval_query(question, state, plan.intent == "continue", history)
            sources = collect_evidence(self.retrieval, body.profile_id, query, body.min_score,
                                       include_memories=bool(state or body.temporary_context))
            output.update(sources.output(), retrieval_query=query)
        if plan.kind != "recall":
            if voice.persona and voice.persona["habits"]["questions"] == "rare" and plan.intent in {"listen", "chat"}:
                allowed = False
            if plan.intent in {"check_in", "quiet"} or (mood.enabled and mood.energy <= -2):
                allowed = False
            recent = state.casual_history[-4:] if state else history[-4:]
            context = {
                "message": social_message, "intent": plan.intent, "kind": plan.kind,
                "language": plan.language, "follow_up_allowed": allowed,
                "recent_social_turns": [] if plan.intent in {"switch", "close", "listen"} else recent,
            }
            if mood.enabled and (mood.energy or mood.playfulness or plan.intent == "check_in"):
                context["echo_mood"] = mood.guidance()
            if plan.kind == "conversation" and practice_question(social_message):
                # The current exchange supplies the exercise. A similar sample can
                # easily import its subject into the question, even without a claim.
                context.update(practice=True, recent_social_turns=recent)
            elif voice.persona:
                previous = previous_request(recent) if plan.intent == "continue" else ""
                examples = find_examples(self.retrieval, body.profile_id, voice.persona["revision"],
                                         social_message, previous, set(sources.allowed) if sources else set())
                if examples:
                    context["reply_examples"] = [item.text() for item in examples]
                    output["reply_example_sources"] = [item.source().model_dump(mode="json") for item in examples]
                    if body.temporary_context:
                        output["reply_examples"] = [
                            {**source, **item.text()} for source, item in zip(output["reply_example_sources"], examples)
                        ]
            draft = generate(self.provider, voice, plan, context, earlier, recall=False)
            parts.append(draft.answer)
            output.update(status="casual", model=self.provider.model, follow_up_question=draft.follow_up_question,
                          conversational_length=len(draft.answer))

        if sources is not None:
            recall = None
            required = ValueCheck.for_question(question, sources)
            if (sources.excerpts or sources.memories) and (not required or required.possible(sources)):
                context = {
                    "question": question, "recent_turns": history, "language": plan.language,
                    "current_topic": state.record.topic if state else None,
                    "follow_up_allowed": allowed, "previous_follow_up_questions": questions,
                    **sources.context(),
                }
                if required:
                    context.update(requested_value=required.kind, follow_up_allowed=False)
                recall = generate(self.provider, voice, plan, context, earlier, recall=True)
                output.update(model=self.provider.model)
                if required and not required.supports(sources, recall):
                    recall = None
            if recall and not recall.insufficient_evidence:
                check_recall(self.provider, question, query, sources, recall)
                parts.append(recall.answer)
                output.update(status="answered", citations=recall.citations, live_citations=recall.live_citations,
                              follow_up_question=recall.follow_up_question)
            else:
                parts.append(reminder(plan, voice, may_follow))
                output.update(status="insufficient_evidence")
        return {**output, "answer": "\n\n".join(parts)}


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
