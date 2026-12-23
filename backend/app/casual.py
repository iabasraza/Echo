"""Recognize complete social turns so a greeting prefix cannot hide a history question."""

import re

from app.style import EMOJI


# Each phrase is social on its own. A message qualifies only if phrases cover all of it.
PHRASES = (
    # Greetings
    r"h+i+", r"he+y+", r"hello+", r"hiya", r"howdy", r"sala+m", r"سلام", r"السلام علیکم",
    r"assalam(?:u|o)? ?(?:o )?alaikum", r"good (?:morning|afternoon|evening)",
    # Check-ins
    r"how (?:are|r) (?:you|u)(?: doing)?(?: today)?", r"how(?:'s| is) it going", r"what(?:'s| is) up",
    r"how(?:'s| is| was) your (?:day|weekend)(?: going)?", r"kaise ho", r"kya haal hai", r"کیسے ہو", r"کیا حال ہے",
    # Thanks, acknowledgements and farewells
    r"thanks(?: a lot)?", r"thank you(?: so much)?", r"that helps", r"shukriya", r"شکریہ",
    r"ok(?:ay)?", r"cool", r"nice", r"great", r"lol", r"(?:ha){2,}",
    r"good ?night", r"(?:good)?bye", r"see (?:you|ya)(?: later| soon)?", r"nice to meet you", r"just saying hi",
    # Invitations and moods
    r"(?:let's|can we|want to) (?:chat|talk)(?: for a (?:bit|while)| about (?:music|movies|books|food|games))?",
    r"(?:tell me|got) a joke", r"make me laugh", r"cheer me up",
    r"i(?:'m| am| feel| just feel) (?:(?:a (?:bit|little)|so|really) )?(?:bored|tired|happy|sad|excited|lonely|stressed)",
    r"i(?:'ve| have)? had a (?:long|rough|great|good|bad) day",
)
PHRASE = rf"(?:{'|'.join(PHRASES)})(?: (?:there|echo))?"
SOCIAL = re.compile(rf"{PHRASE}(?:[ ,.!?؟،;]+{PHRASE})*")
CONTINUATION = {"yes", "yeah", "sure", "yes please", "another one", "one more", "go on", "sounds good"}


def social_turn(message: str, ongoing: bool = False) -> bool:
    without_emoji = EMOJI.sub(" ", message).replace("\ufe0f", "")
    normalized = " ".join(without_emoji.casefold().replace("’", "'").split()).strip(" .!?؟،,")
    if not normalized:
        return bool(EMOJI.search(message))
    return bool(SOCIAL.fullmatch(normalized)) or (ongoing and normalized in CONTINUATION)
