import json

from config import MODEL
from utils.logger import get_logger
from utils.output_validator import sanitize_strings

logger = get_logger(__name__)


def call_claude_json(client, system: str, user_message: str, schema: dict, context: str,
                     max_tokens: int = 4096):
    """
    Ask Claude for JSON matching `schema` and return it as a dict, or None if the
    output is unusable (truncated, refused, or unparseable). Callers fall back to
    their Python-computed values on None, so a bad response never fails a request.

    API errors (network, rate limit, 5xx) are not caught: the SDK already retries
    them, and a real outage should surface.
    """
    response = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        thinking={"type": "between_tools"},
        system=system,
        messages=[{"role": "user", "content": user_message}],
        # Structured outputs: the API guarantees the text is valid JSON for this schema
        output_config={"format": {"type": "json_schema", "schema": schema}},
    )

    if response.stop_reason != "end_turn":
        logger.warning(f"Claude output unusable ({context}): stop_reason={response.stop_reason}. Using fallback.")
        return None

    text = "".join(b.text for b in response.content if b.type == "text").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        logger.error(f"Claude JSON parse failed ({context}): {e}. Using fallback.")
        return None

    if not isinstance(data, dict):
        logger.error(f"Claude JSON was not an object ({context}). Using fallback.")
        return None

    # Compliance filter runs on parsed string values, so it can never break the JSON
    return sanitize_strings(data, context)
