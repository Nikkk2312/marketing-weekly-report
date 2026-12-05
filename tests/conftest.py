from pathlib import Path

import pytest

from weekly_report.definitions import load_definitions

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


@pytest.fixture
def definitions():
    return load_definitions(ROOT / "config" / "definitions.yaml")


@pytest.fixture(autouse=True)
def no_ai_keys(monkeypatch, tmp_path):
    """No test may call a real AI service, even on a machine that has a key set or a .env file in the folder."""
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_MODEL", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # an empty folder, so no .env file is picked up

    def blocked(*args, **kwargs):
        raise AssertionError("a test tried to make a real HTTP call")

    monkeypatch.setattr("weekly_report.ai.requests.post", blocked)


def slide_texts(path) -> list[str]:
    """All the words on each slide of a deck, one string per slide, tables included."""
    from pptx import Presentation

    out = []
    for slide in Presentation(str(path)).slides:
        words = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                words.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    words.append(" | ".join(cell.text for cell in row.cells))
        out.append("\n".join(words))
    return out


def run_cli(capsys, *args):
    """Run the command line. Returns (exit code, stdout, stderr)."""
    from weekly_report.cli import main

    code = main([str(arg) for arg in args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err
