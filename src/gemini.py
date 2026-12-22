"""Gemini live-parsing transport and response handling for the Streamlit app.

Kept free of Streamlit (and of any third-party HTTP client) so the whole
request/response path can be unit-tested with a mocked transport in CI,
where no real Gemini key exists. The web desk mirrors this logic in
``web/worker.mjs``; keep the fallback rules in sync:

* Retry once on the fallback model when the default model is unavailable
  (any 5xx, a network/timeout error, or a 404 for a retired model name)
  or when it returns output that is not a usable cart (empty, truncated,
  or malformed). A second model often succeeds where the first glitched.
* Never retry a quota (429) or key (400 API_KEY_INVALID / 401 / 403)
  failure on the fallback: the same key would fail the same way and the
  retry would only burn quota.
* Never retry a safety block: the same transcript would be blocked again.
* An explicit ``GEMINI_MODEL`` override is used as-is, without fallback.

Mocked tests prove this handling, not that a real key or model answers:
live parsing still needs a visitor's own Gemini API key to verify.
"""

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import quote

from pydantic import ValidationError

try:  # imported as src.gemini (tests) or gemini (Streamlit app)
    from .grounding import extract_json, ground_cart
    from .schema import Cart, SYSTEM_PROMPT
except ImportError:  # pragma: no cover - exercised by the Streamlit entry point
    from grounding import extract_json, ground_cart
    from schema import Cart, SYSTEM_PROMPT

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
FALLBACK_MODEL = "gemini-3.5-flash-lite"
GEMINI_CART_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit": {"type": "string"},
                },
                "required": ["name", "quantity", "unit"],
                "additionalProperties": False,
            },
        },
        "clarification_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["items", "clarification_questions"],
    "additionalProperties": False,
}


class GeminiError(Exception):
    """A live-parsing failure the UI can explain without leaking details.

    ``kind`` is one of: ``quota``, ``key``, ``blocked``, ``unavailable``
    (network/timeout/5xx after any fallback), or ``invalid`` (the model
    answered, but not with a usable cart, after any fallback).
    """

    def __init__(self, kind: str, status: int | None = None):
        super().__init__(kind)
        self.kind = kind
        self.status = status


@dataclass
class GeminiReply:
    status: int
    body: object = None  # parsed JSON body, or None when it was not JSON
    headers: dict = field(default_factory=dict)


# A transport takes (model, transcript, key) and returns a GeminiReply.
# It raises OSError/TimeoutError for network failures.
Transport = Callable[[str, str, str], GeminiReply]


def build_payload(transcript: str) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": transcript}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": GEMINI_CART_SCHEMA,
            "maxOutputTokens": 2500,
        },
    }


def http_transport(model: str, transcript: str, key: str) -> GeminiReply:
    """POST to Gemini with the key in the header, never in the URL.

    Both current ``AQ.`` auth keys and older ``AIza`` standard keys are
    sent the same way; nothing here assumes a key format.
    """
    request = urllib.request.Request(
        f"{GEMINI_URL}/{quote(model, safe='')}:generateContent",
        data=json.dumps(build_payload(transcript)).encode("utf-8"),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            return GeminiReply(response.status, _read_json(response),
                               dict(response.headers))
    except urllib.error.HTTPError as error:  # non-2xx still carries a body
        return GeminiReply(error.code, _read_json(error), dict(error.headers or {}))


def _read_json(response) -> object:
    try:
        return json.loads(response.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError, OSError):
        return None


def _error_reasons(body: object) -> list[str]:
    details = body.get("error", {}).get("details") if isinstance(body, dict) else None
    if not isinstance(details, list):
        return []
    return [d["reason"] for d in details
            if isinstance(d, dict) and isinstance(d.get("reason"), str)]


def cart_from_reply(body: object, transcript: str) -> Cart:
    """Turn a 200 Gemini body into a grounded cart, or raise GeminiError."""
    if not isinstance(body, dict):
        raise GeminiError("invalid")
    feedback = body.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        raise GeminiError("blocked")
    candidates = body.get("candidates")
    candidate = candidates[0] if isinstance(candidates, list) and candidates else None
    if not isinstance(candidate, dict):
        raise GeminiError("invalid")
    if candidate.get("finishReason") not in (None, "STOP"):
        # MAX_TOKENS truncates the JSON; SAFETY/RECITATION/etc. mean the
        # output was withheld. Either way there is no cart to trust here.
        blocked = candidate["finishReason"] in ("SAFETY", "BLOCKLIST",
                                                "PROHIBITED_CONTENT", "SPII")
        raise GeminiError("blocked" if blocked else "invalid")
    parts = candidate.get("content", {}).get("parts") \
        if isinstance(candidate.get("content"), dict) else None
    text = "".join(part["text"] for part in parts or []
                   if isinstance(part, dict) and not part.get("thought")
                   and isinstance(part.get("text"), str))
    try:
        cart = Cart.model_validate_json(extract_json(text))
    except (ValueError, ValidationError) as error:
        raise GeminiError("invalid") from error
    grounded, _removed = ground_cart(cart, transcript)
    return grounded


def parse_order(transcript: str, key: str,
                transport: Transport = http_transport) -> Cart:
    override = os.getenv("GEMINI_MODEL", "").strip()
    models = [override] if override else [DEFAULT_MODEL, FALLBACK_MODEL]
    last_error = GeminiError("invalid")
    for index, model in enumerate(models):
        has_fallback = index + 1 < len(models)
        try:
            reply = transport(model, transcript, key)
        except (OSError, TimeoutError) as error:
            last_error = GeminiError("unavailable")
            if has_fallback:
                continue
            raise last_error from error
        if reply.status == 429:
            raise GeminiError("quota", 429)
        if reply.status in (401, 403) or "API_KEY_INVALID" in _error_reasons(reply.body):
            raise GeminiError("key", reply.status)
        if reply.status >= 500 or reply.status == 404:
            # 404 usually means the model name was retired; the fallback
            # model is exactly the recovery for that.
            last_error = GeminiError("unavailable", reply.status)
            if has_fallback:
                continue
            raise last_error
        if not 200 <= reply.status < 300:
            raise GeminiError("invalid", reply.status)
        try:
            return cart_from_reply(reply.body, transcript)
        except GeminiError as error:
            if error.kind == "blocked" or not has_fallback:
                raise
            last_error = error  # malformed/truncated: try the fallback once
    raise last_error
