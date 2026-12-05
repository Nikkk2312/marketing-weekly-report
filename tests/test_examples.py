"""The files in examples/ are what the demo writes today, so the README never shows stale output."""

from tests.conftest import ROOT, run_cli, slide_texts

EXAMPLES = ROOT / "examples"


def test_example_markdown_is_what_the_demo_writes(tmp_path, capsys):
    code, _, err = run_cli(capsys, "demo", "--out", tmp_path)
    assert code == 0 and err == ""
    assert (tmp_path / "report.md").read_bytes() == (EXAMPLES / "report.md").read_bytes()


def test_example_deck_has_the_same_words_as_a_fresh_demo(tmp_path, capsys):
    run_cli(capsys, "demo", "--out", tmp_path)
    assert slide_texts(tmp_path / "weekly-report-2026-10-18.pptx") == slide_texts(EXAMPLES / "weekly-report-2026-10-18.pptx")


def test_readme_quotes_the_demo_output(tmp_path, capsys):
    _, out, _ = run_cli(capsys, "demo", "--out", "out")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert out.strip() in readme
