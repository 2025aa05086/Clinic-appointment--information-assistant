"""Print transcripts and metrics. Run: python scripts/evaluate.py"""
import json
import platform
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import sklearn  # noqa: E402

from clinic import nlu  # noqa: E402
from clinic.db import ClinicDB  # noqa: E402
from clinic.dialogue import DialogueManager  # noqa: E402
from scripts.scenarios import SCENARIOS  # noqa: E402

TODAY = date(2026, 12, 7)
def load(name):
    return [(t, intent) for intent, texts in
            json.loads((ROOT / "data" / name).read_text()).items() for t in texts]


# DEV set: rules were tuned against it, so it is no longer an unbiased measure.
# FRESH set: written afterwards and never used for tuning; report this one as the honest figure.
HELD_OUT = load("heldout.json")
FRESH = load("test_fresh.json")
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

print(f"Python {platform.python_version()}, scikit-learn {sklearn.__version__}, today={TODAY}")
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

wrong = [(t, g, nlu.classify(nlu.preprocess(t))) for t, g in HELD_OUT
         if nlu.classify(nlu.preprocess(t)) != g]
slot_ok = sum(nlu.extract(t, TODAY) == want for t, want in SLOT_CASES)
latencies.sort()
print(f"\nScenario completion: {passed}/{len(SCENARIOS)}")
print(f"Dev-set intent accuracy (rules tuned on it): {len(HELD_OUT) - len(wrong)}/{len(HELD_OUT)}")
for text, gold, got in wrong:
    print(f"  wrong: '{text}' expected {gold}, got {got}")
fresh_wrong = [(t, g, nlu.classify(nlu.preprocess(t))) for t, g in FRESH
               if nlu.classify(nlu.preprocess(t)) != g]
print(f"Fresh (untuned) intent accuracy: {len(FRESH) - len(fresh_wrong)}/{len(FRESH)}")
for text, gold, got in fresh_wrong:
    print(f"  wrong: '{text}' expected {gold}, got {got}")
print(f"Slot extraction exact match: {slot_ok}/{len(SLOT_CASES)}")
print(f"Latency ms over {len(latencies)} turns: median {latencies[len(latencies)//2]:.2f}, "
      f"max {latencies[-1]:.2f}")


# Optional: compare with the hybrid (rules + Ollama LLM) backend.  python scripts/evaluate.py --llm
if "--llm" in sys.argv:
    from clinic.llm_nlu import OllamaNLU  # noqa: E402
    llm = OllamaNLU()
    ok, message = llm.status()
    print(f"\n--- Hybrid backend: {message}")
    if not ok:
        print("Skipped. Start Ollama and pull the model (see README), then rerun.")
    else:
        print(f"Model {llm.model}, temperature 0, seed 0, host {llm.host}")
        hits, slot_hits, ms = 0, 0, []
        for text, gold in HELD_OUT:
            t0 = time.perf_counter()
            result = llm.understand(text, TODAY)
            ms.append((time.perf_counter() - t0) * 1000)
            got = (result or {}).get("intent") or nlu.classify(nlu.preprocess(text))  # same rule as the dialogue manager
            hits += got == gold
            if got != gold:
                print(f"  wrong: '{text}' expected {gold}, got {got}")
        for text, want in SLOT_CASES:
            found = nlu.extract(text, TODAY)
            result = llm.understand(text, TODAY)
            for key, value in (result or {}).get("slots", {}).items():
                found.setdefault(key, value)
            slot_hits += found == want
        ms.sort()
        print(f"Hybrid intent accuracy: {hits}/{len(HELD_OUT)}   (rules only: "
              f"{len(HELD_OUT) - len(wrong)}/{len(HELD_OUT)})")
        print(f"Hybrid slot exact match: {slot_hits}/{len(SLOT_CASES)}   (rules only: {slot_ok}/{len(SLOT_CASES)})")
        print(f"LLM latency ms per call: median {ms[len(ms)//2]:.0f}, max {ms[-1]:.0f} "
              f"(the first call includes model loading)")