"""Review a conversation persona without uploading its source messages to a provider."""

from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.api import SessionDependency, require_conversation, require_profile
from app.database import ExampleSharing, Message, ProfilePersona
from app.persona import Preview, ResponseHabits, analyze_pairs, exchanges


router = APIRouter(prefix="/profiles/{profile_id}/persona", tags=["Conversation persona"])
Speaker = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    conversation_id: str = Field(min_length=1)
    user_speaker: Speaker
    target_speaker: Speaker

    @model_validator(mode="after")
    def distinct_roles(self):
        if self.user_speaker == self.target_speaker:
            raise ValueError("Select two different participants.")
        return self


class Persona(Pair):
    revision: int = Field(ge=0)
    enabled: bool
    habits: ResponseHabits
    share_reply_examples: StrictBool = Field(default=False, exclude_if=lambda enabled: not enabled)


@router.get("/speakers")
def speakers(profile_id: str, conversation_id: str, session: SessionDependency) -> list[str]:
    require_conversation(session, profile_id, conversation_id)
    return list(session.scalars(select(Message.speaker).where(
        Message.conversation_id == conversation_id, Message.message_type == "message",
        Message.speaker.is_not(None),
    ).distinct().order_by(Message.speaker)))


@router.get("", response_model=Persona | None)
def get_persona(profile_id: str, session: SessionDependency):
    require_profile(session, profile_id)
    row = session.get(ProfilePersona, profile_id)
    if not row:
        return None
    grant = session.get(ExampleSharing, profile_id)
    persona = Persona.model_validate(row)
    persona.share_reply_examples = bool(row.enabled and grant and grant.revision == row.revision)
    return persona


@router.post("/preview")
def preview(profile_id: str, body: Pair, session: SessionDependency) -> Preview:
    require_conversation(session, profile_id, body.conversation_id)
    try:
        return analyze_pairs(exchanges(session, body.conversation_id, body.user_speaker, body.target_speaker))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.put("")
def save_persona(profile_id: str, body: Persona, session: SessionDependency) -> Persona:
    approvals = {("nickname", body.habits.approved_nickname), ("familiarity", body.habits.approved_familiarity)}
    requested = {(kind, value) for kind, value in approvals if value is not None}
    if requested:
        sample = preview(profile_id, body, session)
        if not requested.issubset({(item.kind, item.value) for item in sample.candidates}):
            raise HTTPException(422, "Only cues from the selected pair's preview can be approved.")
    else:
        require_conversation(session, profile_id, body.conversation_id)
        with closing(exchanges(session, body.conversation_id, body.user_speaker, body.target_speaker)) as pairs:
            if next(pairs, None) is None:
                raise HTTPException(422, "No adjacent text replies found for these speakers.")
    saved = body.model_copy(update={"revision": body.revision + 1,
                                    "share_reply_examples": body.enabled and body.share_reply_examples})
    values = saved.model_dump(exclude={"share_reply_examples"})
    conflict = HTTPException(409, "Persona changed. Reload and review the current settings.")
    try:
        if body.revision == 0:
            session.add(ProfilePersona(profile_id=profile_id, **values))
        else:
            changed = session.execute(update(ProfilePersona).where(
                ProfilePersona.profile_id == profile_id, ProfilePersona.revision == body.revision,
            ).values(**values))
            if not changed.rowcount:
                raise conflict
        session.flush()
        session.execute(delete(ExampleSharing).where(ExampleSharing.profile_id == profile_id))
        if saved.share_reply_examples:
            session.add(ExampleSharing(profile_id=profile_id, revision=saved.revision))
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise conflict from error
    return saved
