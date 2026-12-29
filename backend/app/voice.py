"""Shared generation preferences. Keep speaker labels and example consent separate from style settings."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.casual import repeats_example
from app.database import ProfilePersona
from app.persona import AppliedPersona
from app.persona_patterns import MARKERS
from app.style import applied_style


COMFORT = {
    "offer_support": "Express willingness to listen in the speaker's own style.",
    "empathize": "Acknowledge what the user is going through without giving advice.",
    "reassure": "Give a little encouragement specific to their situation.",
}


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

    def retry_guidance(self, intent: str, examples: list[dict]) -> str:
        """Retain the closest sample's manner without repeating its text or saving a new habit."""
        prompt = ("\nText them directly in plain everyday words. Avoid slogans, metaphors, "
                  "puns and motivational quotes. Use a simple sentence you'd say out loud.")
        if intent == "listen" and self.persona and not self.persona["habits"].get("comfort"):
            for value, pattern in MARKERS["comfort"].items():
                if pattern.search(examples[0]["reply"]):
                    return prompt + " " + COMFORT[value]
        return prompt

    def support_fallback(self, language: str, examples: list[dict]) -> str | None:
        """A short acknowledgement for failed Urdu support drafts. No facts or predictions."""
        if not self.persona or language == "english":
            return None
        habits = self.persona["habits"]
        settings = self.style["settings"] if self.style else {}
        formal = habits.get("address") == "aap" or settings.get("tone") == "formal"
        comfort = habits.get("comfort")
        if not comfort and examples:
            sample = examples[0]["reply"]
            comfort = next((k for k, pattern in MARKERS["comfort"].items() if pattern.search(sample)), None)
        if language == "urdu":
            lines = {
                "reassure": "حوصلہ رکھیے، آپ کر سکتے ہیں۔" if formal else "ہمت رکھو، تم کر سکتے ہو۔",
                "offer_support": "آرام سے بتائیے، میں یہیں ہوں۔" if formal else "آرام سے بتاؤ، میں یہیں ہوں۔",
                "empathize": "ہاں، ایسا محسوس ہونا بالکل ٹھیک ہے۔",
            }
        else:
            mixed = language == "english_urdu_mix"
            if mixed:
                reassurance = "Take a breath, " + ("aap se ho jayega." if formal else "tum se ho jayega.")
            elif formal:
                reassurance = "Himmat rakhiye, aap se ho jayega."
            elif habits.get("address") == "tum":
                reassurance = "himaat karo, tum karlo gy"
                if repeats_example(reassurance, examples):
                    reassurance = "tum se ho jayega, fikr mat karo"
            else:
                reassurance = "Himmat rakho, ho jayega."
            lines = {
                "reassure": reassurance,
                "offer_support": ("I'm here, " if mixed else "Main yahin hoon, ")
                                 + ("aaraam se batayein." if formal else "aaraam se batao."),
                "empathize": "Haan, it's okay to feel that way." if mixed else "Haan, aisa mehsoos hona theek hai.",
            }
        text = lines[comfort or "empathize"]
        return text.lower() if settings.get("capitalization") == "mostly_lowercase" else text

    def interview_question(self, language: str, role: str) -> str:
        """Ask about the role the user named without implying past experience."""
        settings = self.style["settings"] if self.style else {}
        if language == "urdu":
            return f"{role} کے کام میں سب سے اہم ہنر کیا ہے؟"
        if language == "english_urdu_mix":
            text = f"{role.capitalize()} ki job mein what matters most?"
        else:
            text = f"{role.capitalize()} ke liye sab se zaroori hunar kya hai?"
        return text.lower() if settings.get("capitalization") == "mostly_lowercase" else text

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
                prompt += "\nThe user is sharing a feeling. Skip greetings and new topics. "
                prompt += COMFORT.get(habits.get("comfort"), "Use the speaker's way of responding to this feeling.")
            if not allow_follow_up:
                prompt += "\nOmit all questions added to keep the chat going, including inline ones."
        if not intent or not self.style:
            return prompt
        language = self.style["settings"]["language"]
        if language == "roman_urdu":
            prompt += "\nSirf Roman Urdu mein jawab dein. Seedhi, rozmarra ki zubaan istemaal karein."
        elif language == "english_urdu_mix":
            prompt += "\nMix everyday English with Roman Urdu naturally in the same reply."
        return prompt
