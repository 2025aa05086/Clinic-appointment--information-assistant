"""Append one JSON line per chat turn, for later error analysis (synthetic data only)."""
import json
import time
from pathlib import Path


def log_turn(user, reply, intent, slots, path="logs/turns.jsonl"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "user": user, "bot": reply,
              "intent": intent, "slots": slots}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")