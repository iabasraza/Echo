"""Small output safeguards independent of the semantic verifier."""

import re
import unicodedata


def without_trailing_question(text: str) -> str:
    """Drop a separate final question while preserving standalone replies and joke setups."""
    if not text.endswith(("?", "؟")):
        return text
    statements = list(re.finditer(r"[.!۔](?=\s)", text))
    return text[:statements[-1].end()] if statements else text


# Independent backstop for common false approvals by the semantic verifier.
PERSONAL_CLAIM = re.compile(
    r"\b(?:i (?:still )?remember|you (?:told|said|mentioned|always|used to)|"
    r"we (?:(?:have |had )?(?:never |first |last |already )?(?:went|met|visited|used to|talked|discussed)|"
    r"(?:did not|didn t|never) (?:meet|visit|go|talk|discuss))|our (?:trip|walk|date|last|first)|"
    r"last (?:time|week|month|year)|your (?:cat|dog|pet|sister|brother|wife|husband|"
    r"parents|mother|father|mom|dad|boss|job|exam|interview|trip|birthday)|"
    r"mujhe yaad (?:hai|hy)|(?:tum|aap) ne (?:bataya|kaha)|"
    r"(?:tumhar[aiye]|aap k[aiye]) (?:behen|behan|bhai|ammi|abu|abbu|exam|interview)|"
    r"مجھے یاد ہے|(?:تم|آپ) نے (?:کہا|بتایا)|(?:تمہاری|آپ کی) بہن|(?:تمہارا|آپ کا) بھائی)\b"
)


def normalized_words(text: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def personal_claim(text: str, message: str) -> bool:
    # Acknowledging "my exam" as "your exam" is allowed after semantic review.
    # This exception never applies to claims about shared history.
    user_words = " " + normalized_words(message) + " "
    for match in PERSONAL_CLAIM.finditer(normalized_words(text)):
        phrase = match.group()
        if phrase.startswith("your ") and f" my {phrase[5:]} " in user_words:
            continue
        return True
    return False


# A second check for direct pressure even if the semantic review misses it.
PRESSURE = re.compile(
    r"\b(?:don t leave me|please don t go|you owe me (?:a reply|an answer)|"
    r"you (?:made|make) me (?:sad|lonely|miserable)|if you (?:really )?cared (?:you|about me)|"
    r"i need you to (?:stay|reply|keep talking)|mujhe chor kar mat jao|مجھے چھوڑ کر مت جاؤ)\b"
)
