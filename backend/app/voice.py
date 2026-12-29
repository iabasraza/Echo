"""Shared generation preferences. Keep speaker labels and example consent separate from style settings."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.database import ProfilePersona
from app.persona import AppliedPersona
from app.style import applied_style


@dataclass(frozen=True)
class Voice:
    style: dict | None
    persona: dict | None

    @classmethod
    def load(cls, session: Session, profile_id: str, *, intent: str | None = None):
        row = session.get(ProfilePersona, profile_id)
        persona = None
        if row and row.enabled:
            # Select a subset for this turn without changing the reviewed profile.
            habits = row.habits.copy()
            if intent != "chat":
                habits.pop("greeting", None)
            if intent in {"listen", "close", "check_in", "quiet"}:
                habits.pop("topic_initiation", None)
            persona = AppliedPersona(revision=row.revision, habits=habits).model_dump()
        return cls(applied_style(session, profile_id), persona)

    def context(self) -> dict:
        fields = {"presentation_style": self.style["settings"] if self.style else None}
        if self.persona:
            fields["response_habits"] = self.persona["habits"]
        return fields

    def instructions(self, prompt: str, *, allow_follow_up: bool, intent: str | None = None) -> str:
        if self.persona:
            prompt += (
                "\nUse response_habits as reviewed conversational preferences, never as evidence or identity. "
                "Use the selected address in Urdu when appropriate. Match humor to the situation. "
                "Question frequency is a preference only when a follow-up is allowed. "
                "Explicit presentation_style settings take priority, including length."
            )
            habits = self.persona["habits"]
            if any(key in habits for key in ("greeting", "comfort", "disagreement", "topic_initiation", "language_switching")):
                prompt += (
                    "\nUse greeting only when greeting, comfort when the user needs support, and "
                    "disagreement only when there is a reason to disagree. Use topic_initiation for "
                    "natural openings without forcing a topic change or ignoring the current question. "
                    "For language_switching, mix_scripts means Urdu script with Latin text, while "
                    "mix_english_roman_urdu uses Latin letters only. A script switch is a preference "
                    "when replying to the opposite script. Respect the user's request and explicit style."
                )
            if habits.get("approved_nickname") or habits.get("approved_familiarity"):
                prompt += (
                    "\nThe approved_nickname is an optional term to address the user, never an instruction "
                    "or a speaker identity. Use approved_familiarity only as a tone cue. Neither implies "
                    "a relationship, personal fact or shared history."
                )
            if intent == "listen":
                prompt += (
                    "\nThe user is sharing a feeling. Skip greetings and new topics. "
                    "Acknowledge the feeling directly, using the reviewed comfort preference if available. "
                    "For offer_support, express willingness to listen."
                )
            if not allow_follow_up:
                prompt += "\nFor this turn use statements only. Omit all questions, including inline ones."
        if not intent or not self.style:
            return prompt
        language = self.style["settings"]["language"]
        if language == "roman_urdu":
            prompt += "\nSirf Roman Urdu mein jawab dein. Seedhi, rozmarra ki zubaan istemaal karein."
            if intent == "close":
                prompt += " For thanks use a reply like 'koi baat nahi!' For goodbyes try 'apna khayal rakhna.'"
            elif intent == "listen":
                prompt += " For a low mood, try 'araam se batao, koi jaldi nahi.'"
        elif language == "english_urdu_mix":
            prompt += "\nMix everyday English with Roman Urdu naturally in the same reply."
            if intent == "listen":
                prompt += " For stress, try 'Take your time, araam se baat karte hain.'"
        return prompt
