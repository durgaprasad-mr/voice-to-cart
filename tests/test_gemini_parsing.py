"""Mocked Gemini live-parsing tests: no key, no network.

These cover the request/response handling around a real Gemini call
(success, malformed output, quota, invalid key, safety block, and the
fallback model). They cannot prove a real key or model answers; that
still needs a visitor's own Gemini API key.
"""

import io
import json
import urllib.error

import pytest

from src import gemini
from src.gemini import GeminiError, GeminiReply, parse_order

TRANSCRIPT = "3 kg rice, 1 kg onions"
CART = {"items": [{"name": "rice", "quantity": 3, "unit": "kg"},
                  {"name": "onions", "quantity": 1, "unit": "kg"}],
        "clarification_questions": []}


def ok(cart=CART, **candidate):
    return GeminiReply(200, {"candidates": [
        {"finishReason": "STOP",
         "content": {"parts": [{"thought": True, "text": "reasoning"},
                               {"text": json.dumps(cart)}]},
         **candidate}]})


class FakeTransport:
    """Records (model, transcript, key) and replays scripted replies."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, model, transcript, key):
        self.calls.append((model, transcript, key))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture(autouse=True)
def no_model_override(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)


def test_success_parses_and_grounds_the_cart():
    transport = FakeTransport(ok())
    cart = parse_order(TRANSCRIPT, "AQ.test-key_123", transport)
    assert [(i.name, i.quantity, i.unit) for i in cart.items] == [
        ("rice", 3, "kg"), ("onions", 1, "kg")]
    # Current AQ. auth keys pass through untouched, like older AIza keys.
    assert transport.calls == [(gemini.DEFAULT_MODEL, TRANSCRIPT, "AQ.test-key_123")]


def test_fenced_json_and_hallucinated_quantity_become_a_question():
    reply = GeminiReply(200, {"candidates": [{"content": {"parts": [
        {"text": "```json\n" + json.dumps({"items": [
            {"name": "rice", "quantity": 5, "unit": "kg"}],
            "clarification_questions": []}) + "\n```"}]}}]})
    cart = parse_order("rice kavali", "key", FakeTransport(reply))
    assert cart.items == []
    assert cart.clarification_questions == [
        "How much rice should I add, and in what unit?"]


@pytest.mark.parametrize("first", [
    GeminiReply(503, None),                                   # 5xx
    GeminiReply(404, {"error": {"status": "NOT_FOUND"}}),     # retired model
    ConnectionError("dns"),                                   # network
    TimeoutError("slow"),                                     # timeout
    GeminiReply(200, None),                                   # non-JSON body
    GeminiReply(200, {"candidates": []}),                     # empty
    GeminiReply(200, {"candidates": [{"finishReason": "MAX_TOKENS",
                                      "content": {"parts": [{"text": '{"items": ['}]}}]}),
    GeminiReply(200, {"candidates": [{"content": {"parts": [
        {"text": "not a cart"}]}}]}),                         # malformed text
    GeminiReply(200, {"candidates": [{"content": {"parts": [
        {"text": '{"items": []}'}]}}]}),                      # schema-invalid
])
def test_unusable_default_model_falls_back_once(first):
    transport = FakeTransport(first, ok())
    cart = parse_order(TRANSCRIPT, "key", transport)
    assert len(cart.items) == 2
    assert [call[0] for call in transport.calls] == [
        gemini.DEFAULT_MODEL, gemini.FALLBACK_MODEL]


@pytest.mark.parametrize("reply,kind", [
    (GeminiReply(429, {"error": {"status": "RESOURCE_EXHAUSTED"}}), "quota"),
    (GeminiReply(400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}), "key"),
    (GeminiReply(403, None), "key"),
    (GeminiReply(200, {"promptFeedback": {"blockReason": "SAFETY"}}), "blocked"),
    (GeminiReply(200, {"candidates": [{"finishReason": "SAFETY"}]}), "blocked"),
])
def test_quota_key_and_block_never_retry_on_the_fallback(reply, kind):
    transport = FakeTransport(reply)
    with pytest.raises(GeminiError) as caught:
        parse_order(TRANSCRIPT, "key", transport)
    assert caught.value.kind == kind
    assert len(transport.calls) == 1  # same key/transcript would fail again


def test_malformed_from_both_models_is_invalid_not_a_cart():
    transport = FakeTransport(GeminiReply(200, {"candidates": []}),
                              GeminiReply(200, {"candidates": []}))
    with pytest.raises(GeminiError) as caught:
        parse_order(TRANSCRIPT, "key", transport)
    assert caught.value.kind == "invalid"
    assert len(transport.calls) == 2


def test_fallback_quota_is_reported_as_quota():
    transport = FakeTransport(GeminiReply(500, None), GeminiReply(429, None))
    with pytest.raises(GeminiError) as caught:
        parse_order(TRANSCRIPT, "key", transport)
    assert caught.value.kind == "quota"


def test_model_override_is_used_as_is_without_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom")
    transport = FakeTransport(GeminiReply(503, None))
    with pytest.raises(GeminiError) as caught:
        parse_order(TRANSCRIPT, "key", transport)
    assert caught.value.kind == "unavailable"
    assert [call[0] for call in transport.calls] == ["gemini-custom"]


def test_http_transport_sends_key_in_header_and_schema_in_body(monkeypatch):
    seen = {}

    class Response(io.BytesIO):
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["key"] = request.get_header("X-goog-api-key")
        seen["body"] = json.loads(request.data)
        seen["timeout"] = timeout
        return Response(json.dumps({"candidates": []}).encode())

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    reply = gemini.http_transport(gemini.DEFAULT_MODEL, TRANSCRIPT, "AQ.test")
    assert reply.status == 200
    assert seen["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + gemini.DEFAULT_MODEL + ":generateContent")
    assert "AQ.test" not in seen["url"]  # key travels in the header only
    assert seen["key"] == "AQ.test"
    assert seen["body"]["contents"][0]["parts"][0]["text"] == TRANSCRIPT
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["body"]["generationConfig"]["responseJsonSchema"] == \
        gemini.GEMINI_CART_SCHEMA
    assert seen["timeout"] == 25


def test_http_transport_keeps_error_status_and_body(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 429, "quota", {},
            io.BytesIO(json.dumps(
                {"error": {"status": "RESOURCE_EXHAUSTED"}}).encode()))

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    reply = gemini.http_transport(gemini.DEFAULT_MODEL, TRANSCRIPT, "key")
    assert reply.status == 429
    assert reply.body["error"]["status"] == "RESOURCE_EXHAUSTED"
