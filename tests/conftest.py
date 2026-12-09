import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TODAY = date(2026, 12, 7)  # fixed Monday so results are reproducible


@pytest.fixture
def db():
    from clinic.db import ClinicDB
    return ClinicDB(today=TODAY)


@pytest.fixture
def bot(db):
    from clinic.dialogue import DialogueManager
    return DialogueManager(db)
