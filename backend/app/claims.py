"""Review the exact text to be returned. Only recall can carry citations."""

import json
from pathlib import Path

from pydantic import ValidationError

from app.casual import PRESSURE, normalized_words, personal_claim
from app.context import Evidence
from app.grounding import contradicts_sources
from app.observability import work
from app.llm import LLMError, LLMProvider, ModelAnswer, ModelRefused, SupportVerdict


PROMPTS = Path(__file__).parent / "prompts"
VERIFY = (PROMPTS / "verify_support.txt").read_text()
CASUAL_VERIFY = (PROMPTS / "verify_casual.txt").read_text()


class UnsupportedConversation(LLMError):
    """A draft failed review. Never show it or use it to prompt another draft."""


def check(provider: LLMProvider, instructions: str, review: dict) -> bool:
    try:
        if stats := work.get():
            stats.provider_calls += 1
        verdict = provider.verify(instructions, json.dumps(review, ensure_ascii=False))
        return SupportVerdict.model_validate(verdict).verdict == "supported"
    except (ModelRefused, ValidationError) as error:
        raise LLMError(502, "Could not verify support for the generated reply.") from error


def check_conversation(provider: LLMProvider, context: dict, answer: ModelAnswer) -> None:
    if answer.citations or answer.live_citations or answer.insufficient_evidence:
        raise LLMError(502, "The model did not return a valid social reply.")
    review = {key: context[key] for key in ("message", "kind", "recent_social_turns")}
    if context["intent"] == "check_in" and "echo_mood" in context:
        review["expected_pace"] = context["echo_mood"]["pace"]
    review.update(answer=answer.answer, follow_up_question=answer.follow_up_question)
    if (not check(provider, CASUAL_VERIFY, review) or personal_claim(answer.answer, context["message"])
            or personal_claim(answer.follow_up_question or "", context["message"])
            or PRESSURE.search(normalized_words(answer.answer + " " + (answer.follow_up_question or "")))):
        raise UnsupportedConversation(502, "The social reply contained an unverified claim. No answer was saved.")


def check_recall(provider: LLMProvider, message: str, query: str, sources: Evidence, answer: ModelAnswer) -> None:
    allowed = sources.allowed
    live_allowed = {memory.id: memory.content for memory in sources.memories}
    if (not answer.citations and not answer.live_citations) or any(
        citation.message_id not in allowed or not any(citation.quote in text for text in allowed[citation.message_id])
        for citation in answer.citations
    ) or any(citation.memory_id not in live_allowed or citation.quote not in live_allowed[citation.memory_id]
             for citation in answer.live_citations):
        raise LLMError(502, "The model reply failed source validation. No generated answer was returned.")
    unique = list({(citation.message_id, citation.quote): citation for citation in answer.citations}.values())
    live_unique = list({(citation.memory_id, citation.quote): citation for citation in answer.live_citations}.values())
    review = {
        "question": message, "retrieval_query": query,
        "answer": answer.answer, "follow_up_question": answer.follow_up_question,
        "historical_excerpts": sources.excerpts,
        "citations": [citation.model_dump() for citation in unique],
        "live_memory": [{"memory_id": key, "text": value} for key, value in live_allowed.items()],
        "live_citations": [citation.model_dump() for citation in live_unique],
    }
    if not check(provider, VERIFY, review) or contradicts_sources(sources, answer):
        raise LLMError(502, "The cited evidence does not establish the generated reply. No answer was saved.")
    answer.citations = unique
    answer.live_citations = live_unique
