"""Print transcripts and metrics.

Run from the repository root:
    python Scripts/evaluate.py                  rules only
    python Scripts/evaluate.py --llm            also rules vs hybrid (needs Ollama, see README)
    python Scripts/evaluate.py --llm --runs 3   repeat the hybrid measurement 3 times

Intent accuracy is reported on two sets:
  dev   data/heldout.json    the keyword rules were tuned on it, so it is a regression check only
  fresh data/test_fresh.json written after tuning and never tuned on: the figure to quote
"""
import json
import platform
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Scripts"))
import sklearn  # noqa: E402

from clinic import nlu  # noqa: E402
from clinic.db import ClinicDB  # noqa: E402
from clinic.dialogue import DialogueManager  # noqa: E402
from Scenario import SCENARIOS  # noqa: E402

TODAY = date(2026, 12, 7)  # fixed so the dates in transcripts and slot cases are reproducible


def load(name):
    """[(text, intent)] from a {intent: [texts]} JSON file in data/."""
    data = json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))
    return [(text, intent) for intent, texts in data.items() for text in texts]


INTENT_SETS = {
    "Dev (rules tuned on it)": load("heldout.json"),
    "Fresh (untuned)": load("test_fresh.json"),
}
# (utterance, expected entities) for slot-extraction accuracy.
SLOT_CASES = [
    ("skin doctor on friday at 4 pm", {"specialty": "dermatology", "day": "2026-12-11", "time": "16:00"}),
    ("heart specialist tomorrow 11:00", {"specialty": "cardiology", "day": "2026-12-08", "time": "11:00"}),
    ("cancel a104", {"booking_id": "A104"}),
    ("my name is ravi", {"patient": "Ravi"}),
    ("12 dec at 5 pm", {"day": "2026-12-12", "time": "17:00"}),
    ("bone doctor on 2026-12-16", {"specialty": "orthopedics", "day": "2026-12-16"}),
    ("child specialist day after tomorrow at 10 am", {"specialty": "pediatrics", "day": "2026-12-09", "time": "10:00"}),
    ("31 feb", {"bad_date": True}),
]


def rules_intent(text):
    return nlu.classify(nlu.preprocess(text))


def median_max(values):
    values = sorted(values)
    return values[len(values) // 2], values[-1]


def run_scenarios():
    """Print every scripted conversation; return (passed, per-turn latencies in ms)."""
    latencies, passed = [], 0
    for name, (turns, expected) in SCENARIOS.items():
        bot = DialogueManager(ClinicDB(today=TODAY))
        print(f"\n=== {name}")
        for turn in turns:
            start = time.perf_counter()
            reply = bot.handle(turn)
            latencies.append((time.perf_counter() - start) * 1000)
            print(f"User: {turn}\nBot:  {reply}")
        ok = expected in reply
        passed += ok
        print(f"Result: {'PASS' if ok else 'FAIL'} ({len(turns)} turns)")
    return passed, latencies


def intent_errors(examples, predict):
    """[(text, gold, predicted)] for every wrong prediction."""
    return [(text, gold, got) for text, gold in examples if (got := predict(text)) != gold]


def print_errors(errors):
    for text, gold, got in errors:
        print(f"  wrong: '{text}' expected {gold}, got {got}")


def rules_report():
    passed, latencies = run_scenarios()
    print(f"\nScenario completion: {passed}/{len(SCENARIOS)}")
    rules_wrong = {}
    for label, examples in INTENT_SETS.items():
        errors = intent_errors(examples, rules_intent)
        rules_wrong[label] = errors
        print(f"{label} intent accuracy: {len(examples) - len(errors)}/{len(examples)}")
        print_errors(errors)
    slot_ok = sum(nlu.extract(text, TODAY) == want for text, want in SLOT_CASES)
    print(f"Slot extraction exact match: {slot_ok}/{len(SLOT_CASES)}")
    med, top = median_max(latencies)
    print(f"Latency ms over {len(latencies)} turns: median {med:.2f}, max {top:.2f}")
    return rules_wrong, slot_ok


def hybrid_once(llm, rules_wrong, slot_ok, verbose):
    """One pass of the hybrid backend over both intent sets and the slot cases.

    The decision rule is the dialogue manager's: the LLM intent is used when the LLM returns one,
    otherwise the rules intent; rules slots win and the LLM may only fill slots the rules left empty.
    Returns ({set label: correct}, slot hits, LLM latencies in ms).
    """
    ms, correct = [], {}

    def ask(text):
        start = time.perf_counter()
        result = llm.understand(text, TODAY) or {}
        ms.append((time.perf_counter() - start) * 1000)
        return result

    for label, examples in INTENT_SETS.items():
        errors = intent_errors(examples, lambda t: ask(t).get("intent") or rules_intent(t))
        correct[label] = len(examples) - len(errors)
        if verbose:
            n = len(examples)
            print(f"{label}: hybrid {correct[label]}/{n}   (rules only: {n - len(rules_wrong[label])}/{n})")
            before = {t for t, _, _ in rules_wrong[label]}
            after = {t for t, _, _ in errors}
            print(f"  fixed by the LLM: {len(before - after)}, broken by the LLM: {len(after - before)}")
            print_errors(errors)

    slot_hits = 0
    for text, want in SLOT_CASES:
        found = nlu.extract(text, TODAY)
        for key, value in ask(text).get("slots", {}).items():
            found.setdefault(key, value)
        slot_hits += found == want
    if verbose:
        print(f"Hybrid slot exact match: {slot_hits}/{len(SLOT_CASES)}   (rules only: {slot_ok}/{len(SLOT_CASES)})")
    return correct, slot_hits, ms


def hybrid_report(rules_wrong, slot_ok, runs):
    from clinic.llm_nlu import OllamaNLU

    llm = OllamaNLU()
    ok, message = llm.status()
    print(f"\n--- Hybrid backend: {message}")
    if not ok:
        print("Skipped. Start Ollama and pull the model (see README), then rerun.")
        return
    print(f"Model {llm.model}, temperature 0, seed 0, host {llm.host}, runs {runs}")
    for run in range(1, runs + 1):
        if runs > 1:
            print(f"\nRun {run}")
        correct, slot_hits, ms = hybrid_once(llm, rules_wrong, slot_ok, verbose=run == 1)
        if run > 1:
            scores = ", ".join(f"{label} {n}" for label, n in correct.items())
            print(f"Intent correct: {scores}; slots {slot_hits}/{len(SLOT_CASES)}")
        med, top = median_max(ms)
        first = " (includes model loading)" if run == 1 else ""
        print(f"LLM latency ms per call over {len(ms)} calls: median {med:.0f}, max {top:.0f}{first}")


def main():
    args = sys.argv[1:]
    runs = int(args[args.index("--runs") + 1]) if "--runs" in args else 1
    print(f"Python {platform.python_version()}, scikit-learn {sklearn.__version__}, today={TODAY}")
    rules_wrong, slot_ok = rules_report()
    if "--llm" in args:
        hybrid_report(rules_wrong, slot_ok, max(runs, 1))


if __name__ == "__main__":
    main()
