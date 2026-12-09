import pytest

from scripts.scenarios import SCENARIOS


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario(bot, name):
    turns, expected = SCENARIOS[name]
    replies = [bot.handle(t) for t in turns]
    assert expected in replies[-1], replies


def test_turn_log_written(tmp_path):
    import json

    from clinic.turnlog import log_turn
    path = tmp_path / "t.jsonl"
    log_turn("hi", "hello", "book", {"day": "2026-12-09"}, path=path)
    assert json.loads(path.read_text())["intent"] == "book"