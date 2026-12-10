# Clinic Appointment Assistant (Phase I, Group 1)

Task-oriented assistant for a **mock clinic directory** with **simulated appointment scheduling**
(book, reschedule, cancel). Synthetic data only; not medical advice.

## Team (Group 1)
| Member | Name | Registration No. | Module |
|---|---|---|---|
| 1 | K PRADEEP | 2025aa05086 | Language understanding (`clinic/nlu.py`, `data/`) |
| 2 | SHAIK JAVEED ANSARI | 2024ad05150 | Dialogue management (`clinic/dialogue.py`) |
| 3 | RAJAGOPALAN V | 2025aa05432 | Data, directory, LLM layer (`clinic/db.py`, `clinic/directory.py`, `clinic/llm_nlu.py`) |
| 4 | BRAJESH KUMAR | 2025aa05047 | Interface, launcher, logging, evaluation (`app.py`, `start.py`, `clinic/turnlog.py`, `Scripts/`) |

Repository: https://github.com/2025aa05086/Clinic-appointment--information-assistant

## Quick start (Linux, macOS, Windows)
    python start.py [port]           # any OS; default port 8501
    ./start.sh [port]                # Linux/macOS wrapper
    start.bat [port]                 # Windows wrapper
Creates `.venv` if missing, installs missing or wrong-version packages, reports whether the app is
already running or the port is busy, and otherwise starts Streamlit.

## Manual setup (tested on Python 3.10.12, Linux/WSL2; Windows not yet tested here)
    python3 -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt  # scikit-learn 1.7.2, streamlit 1.65.0, pytest 9.2.0
No API keys or environment variables are needed (see `.env.example`).

## Run
    streamlit run app.py             # chat UI at http://localhost:8501
    python -m pytest -v              # 72 tests
    python Scripts/evaluate.py       # five use-case transcripts, negative cases, metrics

`clinic.db` (bookings) is created on first start; delete it to reset. Every chat turn is appended
to `logs/turns.jsonl` (git-ignored).

## Optional: hybrid mode with a local LLM (Ollama + Qwen)
The default is rules-only. In hybrid mode a local LLM also reads each message and returns intent and
slots as JSON; the rules still win on conflicts, every LLM value is validated, and any failure falls
back to the rules. The LLM never writes to the database and never skips the yes/no confirmation.
    # Linux:   curl -fsSL https://ollama.com/install.sh | sh
    # Windows/macOS: download the installer from https://ollama.com/download
    ollama pull qwen2.5:3b           # about 2 GB; qwen2.5:1.5b is lighter, qwen2.5:7b is stronger
    export NLU_BACKEND=hybrid        # or use the sidebar toggle in the app (Windows: set NLU_BACKEND=hybrid)
    python start.py
    python Scripts/evaluate.py --llm --runs 3   # rules vs hybrid on the dev and fresh intent sets and slots, 3 runs
Settings: `NLU_BACKEND`, `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT` (see `.env.example`).
Requests use temperature 0 and seed 0. Record the exact model tag and `ollama --version` with any
results you report. Tests use a fake transport and never need Ollama.

Measured on 2026-12-11 with `qwen2.5:3b` (Q4_K_M, Ollama 0.40.21, RTX 4050 Laptop GPU, 3 runs, identical accuracy):
dev intents 37/40 (rules only 40/40), fresh intents 26/30 (rules only 26/30), slots 8/8, about 0.5 s per
LLM call. The 3B model does not beat the rules, so hybrid mode stays off by default.

## Use cases (scripted in Scripts/Scenario.py)
| ID | Scenario | Shows |
|---|---|---|
| UC1 | Directory query: "When is the skin doctor available?" then "And the fee?" | answers, context carry-over |
| UC2 | Booking with missing details | asks for specialty, date, time, alias, then confirms |
| UC3 | Booking then "Actually, make it Friday" | user correction keeps other slots |
| UC4 | Requested slot is taken or invalid | error handling and alternatives |
| UC5 | Reschedule then cancel a booking | ID lookup, multi-step state |
| UC6 | "show my appointments" / "show details of A101" | view a booking by ID or by name/alias, including cancelled |
| UC7 | "Book orthopedics Wednesday after 2 pm" | time range narrows offered slots |
| UC8 | "fees for each department", then "where is the clinic?" | all fees, mock clinic directory |
| UC9 | "show only confirmed bookings this weekend in the name of ravi" | view filters: status, day, weekend, specialty |
Negative cases: past date, unknown booking ID, invalid date (31 Feb), emergency wording.

## Layout
- `clinic/nlu.py` preprocessing, safety check, intent (rules + TF-IDF/logistic regression), entities
- `clinic/dialogue.py` state, slot filling, corrections, confirmation
- `clinic/directory.py` clinic-level facts (address, hours, phone, insurance, parking, ...)
- `clinic/db.py` doctors, slots and booking rules (SQLite)
- `clinic/llm_nlu.py` optional Ollama client + validation (hybrid mode)
- `clinic/turnlog.py` JSONL turn logging
- `start.py` (+ `start.sh`, `start.bat`) cross-platform launcher
- `app.py` Streamlit chat interface with a New chat button; `Scripts/` transcripts + metrics; `tests/` pytest suite
- `data/intents.json` training phrases; `data/heldout.json` separate evaluation phrases

## AI assistance
The test data is generated with Claude (Anthropic).
