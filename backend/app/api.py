"""Profile creation, transactional imports, and historical message browsing."""

from collections import Counter
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Conversation, Message, Participants, Profile
from app.maintenance import delete_profile_data
from app.parser.whatsapp import DateOrder, MessageRecord, ParseError, parse_whatsapp
from app.parser.auto import read_transcript
from app.parser.labelled import parse_labelled
from app.retrieval import usable


router = APIRouter()


def session_for(request: Request):
    with request.app.state.database.sessions() as session:
        yield session


SessionDependency = Annotated[Session, Depends(session_for)]


class ProfileInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)


class ProfileOutput(ProfileInput):
    id: str


class ImportInput(BaseModel):
    """Only the transcript is needed. The format and date order are worked out from it."""
    title: str = Field(default="Chat", min_length=1, max_length=200)
    transcript: str = Field(
        min_length=1, max_length=2_000_000,
        examples=["14/10/2026, 09:01 - Ali: Shall we study Python?\n14/10/2026, 09:02 - Sara: Yes, let's start with functions."],
    )
    transcript_format: Literal["whatsapp", "speaker-labelled"] | None = None
    date_order: DateOrder | None = None
    speakers: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_format(self):
        if self.transcript_format is None:
            # Older clients name the format through its options.
            if self.date_order and self.speakers:
                raise ValueError("Give either date_order or participant labels, not both.")
            self.transcript_format = "whatsapp" if self.date_order else "speaker-labelled" if self.speakers else None
            return self
        if self.transcript_format == "whatsapp":
            if self.date_order is None or self.speakers:
                raise ValueError("WhatsApp imports need date_order and no participant label list.")
        elif self.date_order is not None or not self.speakers:
            raise ValueError("Undated imports need participant labels and no date_order.")
        return self


class ConversationOutput(BaseModel):
    id: str
    profile_id: str
    title: str
    date_order: DateOrder | None
    transcript_format: Literal["whatsapp", "speaker-labelled"]
    message_count: int


class MessageOutput(MessageRecord):
    id: str
    conversation_id: str


class MessagePage(BaseModel):
    items: list[MessageOutput]
    total: int
    limit: int
    offset: int


class SpeakerOutput(BaseModel):
    name: str
    message_count: int


class PeopleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str
    user_speaker: str
    target_speaker: str


def require_profile(session: Session, profile_id: str) -> Profile:
    profile = session.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(404, "Profile not found")
    return profile


def require_conversation(session: Session, profile_id: str, conversation_id: str) -> Conversation:
    require_profile(session, profile_id)
    conversation = session.get(Conversation, conversation_id)
    if conversation is None or conversation.profile_id != profile_id:
        raise HTTPException(404, "Conversation not found in this profile")
    return conversation


@router.post("/profiles", response_model=ProfileOutput, status_code=201)
def create_profile(body: ProfileInput, session: SessionDependency):
    profile = Profile(name=body.name)
    session.add(profile)
    session.commit()
    return profile


@router.get("/profiles", response_model=list[ProfileOutput])
def list_profiles(session: SessionDependency):
    return session.scalars(select(Profile).order_by(Profile.created_at, Profile.id)).all()


@router.patch("/profiles/{profile_id}", response_model=ProfileOutput)
def rename_profile(profile_id: str, body: ProfileInput, session: SessionDependency):
    profile = require_profile(session, profile_id)
    profile.name = body.name
    session.commit()
    return profile


@router.delete("/profiles/{profile_id}", status_code=204)
def delete_profile(profile_id: str, request: Request):
    """Permanently delete a profile, its records, and its semantic index."""
    deleted = delete_profile_data(request.app.state.database, request.app.state.retrieval, profile_id)
    if not deleted:
        raise HTTPException(404, "Profile not found")
    return Response(status_code=204)


@router.post("/profiles/{profile_id}/imports", response_model=ConversationOutput, status_code=201)
def import_transcript(profile_id: str, body: ImportInput, session: SessionDependency):
    require_profile(session, profile_id)
    normalized = body.transcript.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    digest = sha256(normalized.encode("utf-8")).hexdigest()
    duplicate_query = select(Conversation).where(
        Conversation.profile_id == profile_id, Conversation.source_hash == digest,
    )
    if session.scalar(duplicate_query):
        raise HTTPException(409, "This transcript is already imported into this profile")
    transcript_format, date_order = body.transcript_format, body.date_order
    try:
        if transcript_format is None:
            records, transcript_format, date_order = read_transcript(normalized)
        elif transcript_format == "speaker-labelled":
            records = parse_labelled(normalized, speakers=body.speakers)
        else:
            records = parse_whatsapp(normalized, date_order=date_order)
    except ParseError as error:
        raise HTTPException(422, str(error)) from error
    if not records:
        raise HTTPException(422, "No messages found in this transcript.")
    dated = [record.timestamp for record in records if record.timestamp is not None]
    conversation = Conversation(
        profile_id=profile_id, title=body.title, source_hash=digest,
        date_order=date_order, transcript_format=transcript_format, message_count=len(records),
        started_at=min(dated) if dated else None,
        ended_at=max(dated) if dated else None,
    )
    try:
        session.add(conversation)
        session.flush()
        session.add_all([
            Message(conversation_id=conversation.id, **record.model_dump())
            for record in records
        ])
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if session.scalar(duplicate_query):
            raise HTTPException(409, "This transcript is already imported into this profile") from error
        raise
    return conversation


@router.get("/profiles/{profile_id}/conversations", response_model=list[ConversationOutput])
def list_conversations(profile_id: str, session: SessionDependency):
    require_profile(session, profile_id)
    return session.scalars(select(Conversation).where(
        Conversation.profile_id == profile_id,
    ).order_by(Conversation.started_at, Conversation.id)).all()


@router.get("/profiles/{profile_id}/messages", response_model=MessagePage)
def list_messages(
    profile_id: str, session: SessionDependency,
    conversation_id: str | None = None,
    q: str | None = Query(default=None, min_length=1, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    require_profile(session, profile_id)
    filters = [Conversation.profile_id == profile_id]
    if conversation_id:
        require_conversation(session, profile_id, conversation_id)
        filters.append(Message.conversation_id == conversation_id)
    if q:
        filters.append(Message.text.contains(q, autoescape=True))
    query = select(Message).join(Conversation).where(*filters)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(query.order_by(
        Conversation.started_at, Conversation.id, Message.sequence_number,
    ).limit(limit).offset(offset)).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/profiles/{profile_id}/conversations/{conversation_id}/export", response_model=list[MessageOutput])
def export_conversation(profile_id: str, conversation_id: str, session: SessionDependency):
    require_conversation(session, profile_id, conversation_id)
    return session.scalars(select(Message).where(
        Message.conversation_id == conversation_id,
    ).order_by(Message.sequence_number)).all()


@router.get("/profiles/{profile_id}/conversations/{conversation_id}/speakers", response_model=list[SpeakerOutput])
def list_speakers(profile_id: str, conversation_id: str, session: SessionDependency):
    require_conversation(session, profile_id, conversation_id)
    return speakers(session, conversation_id)


def speakers(session: Session, conversation_id: str) -> list[dict]:
    counts = Counter(message.speaker for message in session.scalars(select(Message).where(
        Message.conversation_id == conversation_id, Message.speaker.is_not(None),
    )) if usable(message))
    return [{"name": name, "message_count": count} for name, count in counts.most_common()]


@router.get("/profiles/{profile_id}/people", response_model=PeopleInput | None)
def inspect_people(profile_id: str, session: SessionDependency):
    require_profile(session, profile_id)
    people = session.get(Participants, profile_id)
    if people is None:
        return None
    return PeopleInput(
        conversation_id=people.conversation_id,
        user_speaker=people.user_speaker,
        target_speaker=people.target_speaker,
    )


@router.put("/profiles/{profile_id}/people", response_model=PeopleInput)
def choose_people(profile_id: str, body: PeopleInput, session: SessionDependency):
    """Choose who the user is and who they want to talk to."""
    require_conversation(session, profile_id, body.conversation_id)
    names = {item["name"] for item in speakers(session, body.conversation_id)}
    if body.user_speaker == body.target_speaker or not {body.user_speaker, body.target_speaker} <= names:
        raise HTTPException(422, "Choose two different people from this conversation.")
    session.merge(Participants(profile_id=profile_id, **body.model_dump()))
    session.commit()
    return body
