"""Recognize complete social turns so a greeting prefix cannot hide a history question."""

import re
import unicodedata

from app.style import EMOJI


# Each phrase is social on its own. A message qualifies only if phrases cover all of it.
PHRASES = (
    # Greetings
    r"h+i+", r"he+y+", r"hello+", r"hiya", r"howdy", r"sala+m", r"سلام", r"السلام علیکم",
    r"assalam(?:u|o)? ?(?:o )?alaikum", r"good (?:morning|afternoon|evening)",
    r"yaar", r"kaise (?:hain|ho) aap", r"kya (?:haal|hal|scene) (?:hai|ha|hy)",
    r"(?:main |mein )?(?:theek|thik|acha|achha) (?:hun|hoon)", r"aur (?:tum|aap)",
    r"allah hafiz", r"khuda hafiz", r"اللہ حافظ", r"خدا حافظ",
    # Check-ins
    r"how (?:are|r) (?:you|u)(?: doing)?(?: today)?", r"how(?:'s| is) it going", r"what(?:'s| is) up",
    r"how(?:'s| is| was) your (?:day|weekend)(?: going)?", r"kaise ho", r"کیسے ہو", r"کیا حال ہے",
    # Thanks, acknowledgements and farewells
    r"thanks(?: a lot)?", r"thank you(?: so much)?", r"that helps", r"shukriya", r"شکریہ",
    r"ok(?:ay)?", r"cool", r"nice", r"great", r"lol", r"(?:ha){2,}",
    r"good ?night", r"(?:good)?bye", r"see (?:you|ya)(?: later| soon)?", r"nice to meet you", r"just saying hi",
    # Invitations and moods
    r"(?:i (?:just )?(?:need|want) to|can i) (?:vent|rant|talk)(?: for a (?:bit|minute))?",
    r"(?:today |aaj )?i(?:'m feeling| am feeling|'m| am| feel| just feel) (?:(?:a bit|a little|really|pretty|so|thora|thoda) )?"
    r"(?:overwhelmed|anxious|down|upset|frustrated|bored|tired|happy|sad|excited|lonely|stressed|good|fine|okay)(?: today| right now)?",
    r"(?:aaj )?(?:mera )?(?:mood (?:off|acha|kharab)|dil udaas) (?:hai|hy|ha)",
    r"(?:aaj )?(?:main |mein )?(?:(?:bohat|bohot|bahut|thora|thori) )?"
    r"(?:thak (?:gaya|gayi)|udaas|khush|bore|tired|stressed) (?:hun|hoon)",
    r"(?:آج )?(?:میرا )?(?:دل اداس|موڈ آف|موڈ خراب) ہے", r"میں (?:ٹھیک|اداس|خوش|تھک گیا|تھک گئی) ہوں",
    r"(?:let's|can we|want to) (?:chat|talk)(?: for a (?:bit|while)| about (?:music|movies|books|food|games))?",
    r"(?:tell me|got) a joke", r"make me laugh", r"cheer me up",
    r"i(?:'ve| have)? had a (?:long|rough|great|good|bad) day",
)
PHRASE = rf"(?:{'|'.join(PHRASES)})(?: (?:there|echo))?"
SOCIAL = re.compile(rf"{PHRASE}(?:[ ,.!?؟،;]+{PHRASE})*")
# Restrict topic switches to generic subjects. A free-form suffix could refer to
# a person, a saved preference, or a past event requiring evidence.
SUBJECT = (r"(?:music|movies|books|food|games|cricket|football|sports|travel|cooking|"
           r"art|photography|science|astronomy|space(?: exploration)?|technology|poetry|"
           r"something (?:else|fun|random)|کرکٹ|موسیقی|کتابوں)")
SWITCH = re.compile(
    rf"(?:(?:let's|can we|want to) (?:chat|talk) about {SUBJECT}|"
    rf"(?:chalo )?{SUBJECT} ki baat karte hain|(?:چلو )?{SUBJECT} کی بات کرتے ہیں|"
    r"(?:let's |can we )?change the (?:subject|topic)|kuch aur baat karte hain)"
)
CLOSING = re.compile(r"(?:^|[ ,.!?؟،;])(?:thanks|thank you|shukriya|شکریہ|good ?night|(?:good)?bye|"
                     r"see (?:you|ya)|(?:allah|khuda) hafiz|(?:اللہ|خدا) حافظ)\b")
MOOD = re.compile(r"\b(?:feel|feeling|vent|rant|mood|tired|stressed|sad|lonely|thak|udaas|اداس|موڈ|(?:long|rough|bad) day|overwhelmed|anxious|upset|frustrated)\b")
CONTINUATION = {"yes", "yeah", "sure", "yes please", "another one", "one more", "sounds good",
                "no thanks", "not really", "haan", "han", "bilkul", "theek hai", "ہاں", "جی"}
EXPAND = {"tell me more", "go on", "continue", "aur batao", "aur sunao", "اور بتاؤ", "اور سناؤ"}


def without_trailing_question(text: str) -> str:
    """Drop a separate final question while preserving standalone replies and joke setups."""
    if not text.endswith(("?", "؟")):
        return text
    statements = list(re.finditer(r"[.!۔](?=\s)", text))
    return text[:statements[-1].end()] if statements else text


def normalize(message: str) -> str:
    text = EMOJI.sub(" ", message).replace("\ufe0f", "")
    return " ".join(text.casefold().replace("’", "'").split()).strip(" .!?؟،,۔")


def social_intent(message: str, history: list[dict], last_question: str | None = None) -> str | None:
    """Classify a complete message using only consecutive stored social turns."""
    text = normalize(message)
    if not text:
        return "chat" if EMOJI.search(message) else None
    if SWITCH.fullmatch(text):
        return "switch"
    # Only accept one option from the last stored social question. Never match
    # a prefix of the user's message or trust client-supplied recent turns.
    if history and last_question and text.isalpha():
        choices = re.findall(r"\b(\w+) (?:or|ya|یا) (\w+)\b", normalize(last_question))
        if any(text in pair for pair in choices):
            return "continue"
    if history and text in EXPAND:
        return "continue"
    if SOCIAL.fullmatch(text) or (history and text in CONTINUATION):
        if CLOSING.search(text):
            return "close"
        if MOOD.search(text):
            return "listen"
        return "chat"
    return None


def social_context(message: str | None, history: list[dict], last_question: str | None) -> tuple[str | None, list[dict]]:
    """Replay topic boundaries from complete, consecutive stored social pairs."""
    recent = []
    discussing_subject = False
    for index in range(0, len(history), 2):
        previous = social_intent(history[index]["content"], recent)
        if previous == "close":
            recent = []
            discussing_subject = False
            continue
        if previous == "switch" or (previous == "listen" and discussing_subject):
            recent = []
            discussing_subject = previous == "switch"
        recent.extend(history[index:index + 2])

    intent = social_intent(message, recent, last_question) if message else None
    if intent in {"switch", "close"} or (intent == "listen" and discussing_subject):
        recent = []
    return intent, recent


# Independent backstop for common false approvals by the semantic verifier.
# These details are never needed to answer the supported social intents.
PERSONAL_CLAIM = re.compile(
    r"\b(?:i (?:still )?remember|you (?:told|said|mentioned|always|used to)|"
    r"we (?:went|met|visited|used to|talked|discussed)|our (?:trip|walk|date|last|first)|"
    r"last (?:time|week|month|year)|your (?:cat|dog|pet|sister|brother|wife|husband|"
    r"parents|mother|father|mom|dad|boss|job|exam|interview|trip|birthday)|"
    r"mujhe yaad (?:hai|hy)|(?:tum|aap) ne (?:bataya|kaha)|"
    r"(?:tumhar[aiye]|aap k[aiye]) (?:behen|behan|bhai|ammi|abu|abbu|exam|interview)|"
    r"مجھے یاد ہے|(?:تم|آپ) نے (?:کہا|بتایا)|(?:تمہاری|آپ کی) بہن|(?:تمہارا|آپ کا) بھائی)\b"
)


def personal_claim(text: str) -> bool:
    words = " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))
    return bool(PERSONAL_CLAIM.search(words))
