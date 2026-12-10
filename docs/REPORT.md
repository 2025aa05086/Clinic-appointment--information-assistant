# Clinic Appointment Information Assistant: Phase I Technical Report
Course: Conversational AI (S1-26_AIMLCZG521), Assignment 1, Group 1.
Fill in the `[ ]` placeholders (names, registration numbers, links, timestamps) before export to PDF.

## 1. Cover and team
| Member | Name | Registration No. | Module |
|---|---|---|---|
| Member 1 | K PRADEEP | 2025aa05086 | Language understanding: `clinic/nlu.py`, `data/*.json` |
| Member 2 | SHAIK JAVEED ANSARI | 2024ad05150 | Dialogue management: `clinic/dialogue.py` |
| Member 3 | RAJAGOPALAN V | 2025aa05432 | Data, directory and LLM integration: `clinic/db.py`, `clinic/directory.py`, `clinic/llm_nlu.py` |
| Member 4 | BRAJESH KUMAR | 2025aa05047 | Interface, launcher, logging, evaluation: `app.py`, `start.py`, `clinic/turnlog.py`, `scripts/` |

GitHub: https://github.com/2025aa05086/Clinic-appointment--information-assistant (tag `assignment-1`, still to be created). Stream video: [link].

## 2. Abstract
A text assistant for a fictional clinic. It answers directory questions (doctors, fees, working days,
address, hours, phone, insurance, parking, payments, policy), simulates booking, rescheduling and
cancelling appointments, and shows booking details by ID or alias. It keeps dialogue state across turns,
asks for missing details, validates dates and slots, understands time preferences such as "after 2 pm",
applies user corrections and asks for confirmation before changing anything. Intent detection is rules
plus a TF-IDF/logistic-regression classifier, with an optional local LLM (Ollama, Qwen) as a validated
hybrid layer; the dialogue manager is rule-based; bookings live in SQLite. All data is synthetic.

## 3. D1. Problem, users, objectives
- **Problem:** front-desk staff spend time on repetitive calls (availability, fees, hours) and slot
  juggling. Patients cannot get quick answers out of hours.
- **Target users:** adult patients or carers of a small outpatient clinic.
- **Benefits:** instant answers, fewer phone calls, fewer booking mistakes (double booking, past dates).
- **Boundaries:** no medical advice or triage (emergency wording gets a 112 message), no real patient
  data (aliases only), no real calendar or payment integration, English only, text only.
- **Measurable objectives:** (O1) at least 90% of scripted scenarios complete; (O2) at least 85% intent
  accuracy on held-out phrases; (O3) slot-extraction exact match at least 85%; (O4) zero double
  bookings; (O5) median turn latency under 100 ms in rules mode; (O6) the optional hybrid mode scores at
  least as high as rules-only on the fresh intent set (to be measured with the real model).
- **Functional requirements:** FR1 answer directory questions; FR2 book; FR3 reschedule; FR4 cancel;
  FR5 ask for missing slots; FR6 accept corrections; FR7 confirm before writing; FR8 reject invalid
  input with a helpful message; FR9 emergency screening; FR10 log turns; FR11 view bookings by ID or alias, including cancelled ones, filtered by status (active, cancelled/inactive,
  all), day, "this weekend" or specialty;
  FR12 time preferences ("after 2 pm", "before noon") narrow the offered slots; FR13 list all doctors'
  fees when no specialty is given; FR14 optional LLM understanding that can never skip confirmation or
  write to the database; FR15 start a new chat without losing saved bookings.

### Use-case table
| ID | User input (example) | Expected behaviour | Success criterion |
|---|---|---|---|
| UC1 | "When is the skin doctor available?" / "And the fee?" | Lists working days and next open dates; fee answered from context | Fee INR 600 returned without repeating the specialty |
| UC2 | "I need an appointment" then skin, Wednesday, 10 am, Ravi, yes | Asks for each missing slot in turn, confirms, books | Booking ID returned; slot no longer free |
| UC3 | "Book dermatology Wednesday 11 am", name, "Actually, make it Friday" | Updates the day only, keeps other slots, asks to confirm again | Confirmation shows Friday, 11:00, same name |
| UC4 | "Book cardiology Tuesday at 2 pm" | Rejects 14:00, lists free times, continues | Final booking at a free time |
| UC5 | Book, "Reschedule A101", then "Cancel booking A101" | Looks up the ID, moves, then cancels after confirmation | Slot freed; message "A101 is cancelled" |
| UC6 | "show my appointments", then alias or "show details of A101" | Looks up by ID or alias; shows doctor, date, time, fee, status | Details match the booking; cancelled bookings show status |
| UC7 | "Book orthopedics on Wednesday after 2 pm", then "4 pm" | Treats "after 2 pm" as a range, offers only later free slots, books the chosen one | Offered times are all after 14:00; booking at 16:00 |
| UC8 | "What are the fees for each department?", "Where is the clinic?" | Lists all fees (ignores an earlier specialty), then answers the address from the mock directory | Five fees listed; address returned |
| UC9 | Two bookings under one alias, then "show only confirmed bookings this weekend in the name of ravi" | Applies the status and weekend filters, lists only matching bookings with their details | Only the Saturday booking is returned; "active" beats "all"; "inactive" returns cancelled ones |
| NEG1-4 | past date, unknown ID, 31 Feb, "I have chest pain" | Clear refusal or error, state not corrupted | Expected error text returned |

## 4. D2. Architecture and design
### High-level pipeline
```mermaid
flowchart LR
  U[User] --> UI[Streamlit chat + New chat: app.py]
  UI --> P[Preprocess + emergency check: nlu.py]
  P --> I[Intent: keyword rules then TF-IDF + LogReg]
  P --> E[Entities: regex, dates, times, time ranges]
  P -.optional.-> LLM[Ollama + Qwen: llm_nlu.py, JSON out, validated]
  LLM -.slots + intent.-> DM
  I --> DM[Dialogue manager: dialogue.py]
  E --> DM
  DM -->|info| DIR[directory.py facts + doctor fees]
  DM -->|view| DB
  DM -->|book / reschedule / cancel after yes| DB[(SQLite: slots, bookings)]
  DM --> R[Template response]
  R --> UI
  UI --> L[turnlog.py: logs/turns.jsonl]
```
Dashed arrows are the optional hybrid path; if the LLM is absent or fails, the rules path alone runs.
### Dialogue state
`intent`, `slots` (specialty, day, time, patient, booking_id, and the range slots `time_after` /
`time_before`), `awaiting` (the slot just asked for, or `lookup` while waiting for a booking ID or alias),
`view_status` (active, cancelled or all) and `confirming` (a write is waiting for yes/no). Lookups and
info questions never change the task in progress. State is held in the Streamlit session per user. Bookings
persist in SQLite. Any new slot value or intent resets `confirming`, so a correction is always
re-confirmed.
### Module interfaces
| Module | Main interface | Responsibility |
|---|---|---|
| nlu.py | `preprocess(text)`, `is_emergency(text)`, `classify(text)`, `extract(text, today)`, `parse_time_bound(text)` | text to intent, entities and time ranges |
| dialogue.py | `DialogueManager(db, llm=None).handle(text) -> str`, `reset()` | state, slot filling, corrections, confirmation |
| directory.py | `match_topic(text)`, `answer(topic)` | clinic-level facts |
| db.py | `doctor`, `free_times`, `next_days`, `book`, `get`, `lookup`, `bookings_for`, `cancel`, `reschedule`; `BookingError` | slots and booking rules |
| llm_nlu.py | `OllamaNLU(...).understand(text, today, context)`, `status()`, `validate(...)`, `from_env()` | optional LLM intent and slots, validated, falls back to None |
| turnlog.py | `log_turn(user, reply, intent, slots)` | JSONL logging |
| start.py (+ start.sh, start.bat) | `python start.py [port]` | venv, package check, port check, launch (Linux, macOS, Windows) |

### Technology decisions
| Decision | Choice | Why | Trade-off |
|---|---|---|---|
| Intent model | Keyword rules + TF-IDF (1-2 grams) + LogisticRegression (scikit-learn 1.7.2) | small data, fast, explainable, no API key | misses unseen phrasing (see limitations) |
| Entities | Regex and date/time parsers | closed domain, deterministic, testable | fixed vocabulary |
| Optional LLM (hybrid) | Local Ollama, `qwen2.5:3b`, temperature 0, seed 0, JSON output; stdlib HTTP client | free, offline, no key, private; better coverage of unseen phrasing | needs install and about 2 GB; slower; non-deterministic across hardware, so outputs are validated and rules win on conflicts |
| Dialogue | Rule-based slot filling with explicit confirmation | writes must be safe and reproducible | less flexible than an LLM |
| Storage | SQLite | zero setup, transactions, persistent | single user/process |
| UI | Streamlit 1.65.0 | quick chat UI with a state sidebar and a New chat button | not production grade |
| Launcher | Stdlib-only `start.py` with thin shell and batch wrappers | one tested path on every OS, no packages needed before the venv exists | Windows path not yet tested |
| Responses | Templates | no hallucination on fees, dates or IDs | less natural wording |
In rules-only mode no pre-trained model is used; the classifier is trained at start-up from `data/intents.json` (100 phrases).

### Hybrid mode (optional)
`DialogueManager(db, llm=OllamaNLU())`. After the rules run, the LLM is asked for `{intent, slots}`.
Validation (`clinic/llm_nlu.py: validate`) drops unknown specialties, impossible dates or times, IDs
not in the text and names not literally in the text. The rules win on slot conflicts, the LLM intent
is used when present, and any error or timeout falls back to rules (30 s back-off). In-task intent
switching, the emergency check, yes/no confirmation and all database writes stay in code.
Evaluation: `python scripts/evaluate.py --llm` (rules vs hybrid; report model tag, `ollama --version`,
hardware and date). Results with the real model: [to be measured; not yet run].

## 5. D3. Implementation summary
Start: `python start.py` (creates `.venv`, installs pinned packages, checks the port, launches Streamlit at
http://localhost:8501), or `streamlit run app.py`. Nine use cases and four negative cases run via
`scripts/evaluate.py` (transcripts in `docs/transcripts_and_metrics.txt`). Key behaviours: info questions asked mid-booking are
answered and the booking resumes; unknown IDs and unavailable slots are re-asked; "stop" clears state;
"after/before X" narrows the offered times instead of being read as an exact slot; "each/all" overrides a
remembered specialty; a booking can be viewed by ID or alias, including cancelled ones, and filtered by day, "this weekend" or specialty; input is truncated
to 300 characters; exceptions in the UI reset the dialogue instead of crashing.

Evidence in the appendices of the PDF: **Appendix A** conversation transcripts (all use cases and negative
cases) and metrics, **Appendix B** the full pytest output, **Appendix C** key source excerpts per member,
**Appendix D** screenshots from BITS Prayogshala (to be added by the team).

## 6. D4. Tests and results
Environment: Python 3.10.12, scikit-learn 1.7.2, streamlit 1.65.0, pytest 9.2.0 (`docs/pip_freeze.txt`).
Reference date fixed to 2026-12-07 so results are reproducible. Raw output: `docs/pytest_results.txt`.
**72 of 72 tests passed.** Scenario tests are in `scripts/scenarios.py` (13 scripted conversations).

| Test | Type | Expected | Actual |
|---|---|---|---|
| UC1 directory query | scenario | fee INR 600 | pass |
| UC2 booking with missing details | scenario | booking ID A101 | pass |
| UC3 correction to Friday | scenario | booking ID A101 | pass |
| UC4 slot unavailable | scenario | recovers, books | pass |
| UC5 reschedule then cancel | scenario | "A101 is cancelled" | pass |
| UC6 view booking details | scenario | details shown by ID and alias | pass |
| UC7 time-range preference | scenario | only slots after 14:00 offered; booking at 16:00 | pass |
| UC8 all fees, then clinic address | scenario | five fees; "Garden Road" | pass |
| UC9 filtered view (weekend) | scenario | only the Saturday booking | pass |
| view by ID, by alias, cancelled, unknown ID | functional | correct details or clear error | pass |
| view filters: day, weekend, specialty, "active" beats "all", "inactive" = cancelled, filter kept across the name prompt | functional | only matching bookings | pass |
| fee question without specialty | functional | all fees listed | pass |
| LLM reply invalid, hallucinated name, server down | robustness (fake transport) | dropped or falls back to rules | pass |
| LLM tries to skip confirmation or cancel on a "show" request | safety | blocked | pass |
| NEG1 past date | negative | "not a future date" | pass |
| NEG2 unknown booking ID | negative | "no active booking" | pass |
| NEG3 31 Feb | negative | "does not exist" | pass |
| NEG4 emergency wording | negative | emergency message | pass |
| empty input, 5000-char input | edge | no crash | pass |
| "no" at confirmation | edge | nothing changed | pass |
| double booking via chat | edge | rejected | pass |
| reschedule to taken slot | edge | rejected | pass |
| info question mid-booking | context | answered, state kept | pass |
| directory topics (address, hours, insurance, access) | functional | matching answer | pass |

### Metrics (justification)
| Metric | Why chosen | Result |
|---|---|---|
| Scenario completion rate | measures whether users finish tasks (O1) | 13/13 |
| Intent accuracy, dev set `data/heldout.json` (40 phrases) | regression check only: rules were tuned on it after it exposed 4 misses | 40/40 (not an unbiased figure) |
| Intent accuracy, fresh set `data/test_fresh.json` (30 phrases written after tuning, never tuned on) | NLU quality on unseen wording (O2); this is the figure to quote | 26/30 = 86.7% |
| Slot-extraction exact match (8 cases) | wrong slots cause wrong bookings (O3) | 8/8 |
| Double bookings | safety invariant (O4) | 0 (tests) |
| Median / max latency over 29 turns | responsiveness (O5) | about 0.2 ms / about 3 ms |
Measurements come from `python scripts/evaluate.py`; rerun it to reproduce (latency varies by machine).
Latency was only measured on single runs on one machine; no real-user study was done.

## 7. Known limitations and defects
- Fresh-set misses (4 of 30, deliberately left untuned): "scratch my appointment please" (read as book),
  "kindly void booking A104" (read as reschedule), "can you pull up booking a101" (no intent) and "what is
  booked under my name" (read as info). Keyword rules cover only the vocabulary we thought of.
- Viewing a booking needs only its ID or the alias, with no authentication (acceptable for a simulation).
- View filters understand a named day, "this weekend" and a specialty; ranges such as "next week" or "in December" and time-of-day filters are not supported.
- Small training set (100 phrases) and small held-out sets; accuracy figures are indicative only.
- Single doctor per specialty, one location, English only, fixed slot times, no real calendar.
- Names: only a single alphabetic token or "my name is X" is captured.
- Dates: "next week" and bare times such as "at 10" are not parsed by the rules (the optional LLM can help).
- The hybrid mode has not yet been measured with the real model; no claim is made about its accuracy.
- Typos in keywords (for example "apppointment") are only handled by the TF-IDF fallback or the LLM.
- Windows launcher (`start.bat`, `netstat` parsing) is written but untested.
- The dev intent set was used to tune rules; only the fresh set is an unbiased figure and must not be tuned on.
- Dialogue state lives in memory per browser session; restarting loses unfinished requests.
- Booking IDs are sequential and unauthenticated (anyone can cancel any ID): acceptable for a simulation.
- Not tested on BITS Prayogshala yet; screenshots still to be added.
- Real-user completion rate has not been measured.

## 7a. Reproducibility
- Environment: Python 3.10.12 (Linux/WSL2); `requirements.txt` pins scikit-learn 1.7.2, streamlit 1.65.0, pytest 9.2.0;
  full list in `docs/pip_freeze.txt`.
- Commands: `python start.py` (app), `python -m pytest -v` (tests), `python scripts/evaluate.py`
  (transcripts and metrics), `python scripts/evaluate.py --llm` (hybrid comparison, needs Ollama).
- Fixed reference date 2026-12-07 for tests and evaluation; fresh in-memory database per scenario.
- LLM settings when used: model tag `qwen2.5:3b` (record the exact tag and `ollama --version`), temperature 0,
  seed 0, `num_predict` 200, JSON output, 30 s timeout. No quantization setting is chosen by us: use the
  Ollama default for the tag and record it. Batch size is 1 (one message per call).
- Datasets: `data/intents.json` (training), `data/heldout.json` (dev, tuned on), `data/test_fresh.json` (never tuned on).

## 8. Proposed Phase II
Measure and tune the hybrid LLM layer (already built in Phase I as an optional mode) against the fresh
set, consider an LLM planner with tool calls for the dialogue, retrieval over a longer clinic FAQ with
citations, multiple doctors per specialty and locations, reminders, authentication for lookups, and an
evaluation with real testers.

## 9. Individual contribution matrix
| Member | Name, Reg. No. | Owned feature | Files / functions | Commits / PRs | Video timestamp |
|---|---|---|---|---|---|
| 1 | K PRADEEP, 2025aa05086 | Intent, entities, time ranges, training and test data | clinic/nlu.py (`classify`, `extract`, `parse_time_bound`), data/*.json, tests/test_nlu.py | 22da2db; PR #1 | [mm:ss-mm:ss] |
| 2 | SHAIK JAVEED ANSARI, 2024ad05150 | Dialogue management: slots, corrections, confirmation, view and its filters, time prompts | clinic/dialogue.py (`handle`, `_next`, `_view`, `_day_filter`, `_info`, `_time_prompt`), tests/test_dialogue.py, tests/test_view.py | 83aa118; PR #2 | [mm:ss-mm:ss] |
| 3 | RAJAGOPALAN V, 2025aa05432 | Data, booking rules, clinic directory, optional LLM layer | clinic/db.py (`book`, `lookup`, `bookings_for`), clinic/directory.py, clinic/llm_nlu.py (`validate`, `OllamaNLU`), tests/test_db.py, tests/test_llm_nlu.py, tests/test_llm_integration.py | 7be0b0e, 5ba473c, b99db26, 8b4e080, 1e8fea7, 1586ecf; PR #5 | [mm:ss-mm:ss] |
| 4 | BRAJESH KUMAR, 2025aa05047 | UI, launcher, logging, evaluation | app.py (chat, New chat, hybrid toggle), start.py/start.sh/start.bat, clinic/turnlog.py, scripts/evaluate.py, scripts/scenarios.py, tests/test_scenarios.py | 8c28334, ebd6ec2, c32b7cb; PRs #3, #4 | [mm:ss-mm:ss] |
Commit IDs refer to https://github.com/2025aa05086/Clinic-appointment--information-assistant/commit/<id>; pull requests to https://github.com/2025aa05086/Clinic-appointment--information-assistant/pull/<number>.
Challenge and resolution for each member: [to be written by each member].

## 10. AI assistance disclosure
The initial code, tests and this report draft were produced with Claude (Anthropic) via Claude Code, and
later features were added in interactive Claude Code sessions: the clinic directory, intent data and
separate dev and fresh test sets, turn logging, the optional Ollama hybrid layer, booking lookup,
time-range preferences, fee and "each/all" handling, the New chat button and the cross-platform launcher.
Claude also ran the tests and wrote the evidence files in `docs/`. It did not make Git commits, record
the video, or run anything on Prayogshala. The team reviewed the code. [Each member: list what you wrote or
changed yourself and be ready to explain it.]

## 11. References
scikit-learn documentation (TfidfVectorizer, LogisticRegression); Streamlit chat elements documentation;
Python `sqlite3` documentation; course handout L1-L8. [Add any others you used.]
