from pathlib import Path

import pytest

from weekly_report.definitions import load_definitions

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def definitions():
    return load_definitions(ROOT / "config" / "definitions.yaml")
