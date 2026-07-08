import re
from utils.logger import get_logger

logger = get_logger(__name__)

# Words Claude is never allowed to use in output
BANNED_PHRASES = [
    "recommend", "suggestion", "should", "consider",
    "you might", "you could", "we think", "we believe",
    "in our opinion", "it appears", "seems like",
    "likely to", "probably will", "expected to move",
    "i would", "i think", "i believe", "i suggest",
    "advise", "advice", "best bet", "good idea",
    "worth considering", "you may want"
]


def remove_sentence_containing(text: str, phrase: str) -> str:
    """Remove any sentence containing a banned phrase."""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    clean = [s for s in sentences if phrase.lower() not in s.lower()]
    return ' '.join(clean)


def validate_output(text: str, context: str = "") -> str:
    """
    Scans Claude output for banned advisory language.
    Removes offending sentences and logs violations.
    Returns clean text.
    """
    original = text

    for phrase in BANNED_PHRASES:
        if phrase.lower() in text.lower():
            logger.warning(
                f"COMPLIANCE FLAG: banned phrase '{phrase}' "
                f"found in output. Context: {context}. Removing sentence."
            )
            text = remove_sentence_containing(text, phrase)

    if text != original:
        logger.info(f"Output sanitized for context: {context}")

    return text.strip()


def build_payload(data: dict) -> str:
    """
    Converts a structured Python dict into a clean
    JSON string for Claude to format.
    Claude receives facts only — no raw market data dumps.
    """
    import json
    return json.dumps(data, default=str, indent=2)