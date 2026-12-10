"""Unit tests for the optional LLM layer. A fake transport is used, so no Ollama is needed."""
import json

from clinic.llm_nlu import OllamaNLU, validate
from conftest import TODAY


def fake(content):
    """Transport returning `content` (dict -> JSON, str -> raw) as Ollama would."""
    def post(url, payload, timeout):
        assert payload["options"]["temperature"] == 0 and payload["format"] == "json"
        return {"message": {"content": content if isinstance(content, str) else json.dumps(content)}}
    return post


def failing(url, payload, timeout):
    raise ConnectionRefusedError("no server")


def test_valid_reply_is_parsed():
    llm = OllamaNLU(post=fake({"intent": "book", "slots": {"specialty": "cardiology",
                                                            "day": "2026-12-11", "time": "16:00"}}))
    got = llm.understand("heart doctor friday 4pm", TODAY)
    assert got == {"intent": "book", "slots": {"specialty": "cardiology", "day": "2026-12-11",
                                               "time": "16:00"}}


def test_garbage_json_returns_none():
    assert OllamaNLU(post=fake("not json at all")).understand("hi", TODAY) is None


def test_invalid_values_are_dropped():
    raw = {"intent": "dance", "slots": {"specialty": "astrology", "day": "2026-02-31",
                                         "time": "25:99", "booking_id": "A999", "patient": "Zed"}}
    assert validate(raw, "hello there", TODAY) == {"intent": None, "slots": {}}


def test_name_not_in_message_is_rejected_as_hallucinated():
    assert validate({"intent": None, "slots": {"patient": "Ravi"}}, "hello", TODAY)["slots"] == {}
    assert validate({"intent": None, "slots": {"patient": "ravi"}}, "ravi", TODAY)["slots"] == \
        {"patient": "Ravi"}


def test_server_down_falls_back_and_backs_off():
    calls = []

    def counting(*a):
        calls.append(1)
        return failing(*a)
    llm = OllamaNLU(post=counting)
    assert llm.understand("hi", TODAY) is None
    assert llm.understand("hi", TODAY) is None  # skipped during the cooldown
    assert len(calls) == 1 and "ConnectionRefusedError" in llm.last_error
