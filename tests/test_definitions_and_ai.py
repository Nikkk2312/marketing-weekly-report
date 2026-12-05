"""The definitions file is checked before anything is counted, and the optional AI draft can never break a run."""

from datetime import date

import pytest

from tests.conftest import ROOT, SAMPLES
from weekly_report import ai
from weekly_report.cli import build_report
from weekly_report.definitions import check_definitions, definition_warnings, in_scope, load_definitions, source_name
from weekly_report.errors import InputError
from weekly_report.loaders import load_enquiries, load_platform_csv

# ---- definitions -------------------------------------------------------------------


def test_shipped_definitions_load_clean():
    definitions = load_definitions(ROOT / "config" / "definitions.yaml")
    assert definition_warnings(definitions) == []
    assert definitions["rounding"] == 0 and len(definitions["campaigns_in_scope"]) == 4


def test_no_file_gives_the_defaults():
    definitions = load_definitions(None)
    assert definitions["currency_symbol"] == "$" and definitions["campaigns_in_scope"] == [] and definitions["genuine_enquiry"]["designation_required"] is True


def test_a_single_word_is_read_as_a_list_of_one():
    # Without this, "Search" would be walked letter by letter and match every campaign that starts with S, e, a ...
    definitions = check_definitions({"campaigns_in_scope": "Search", "genuine_enquiry": {"message_reject_if_any": "job"}, "next_week": "Call sales"})
    assert definitions["campaigns_in_scope"] == ["Search"] and definitions["next_week"] == ["Call sales"]
    assert definitions["genuine_enquiry"]["message_reject_if_any"] == ["job"]
    assert in_scope("Search - Fleet", definitions) and not in_scope("Events - Autumn", definitions)


def test_blank_scope_entries_do_not_match_everything():
    definitions = check_definitions({"campaigns_in_scope": ["", "Search"]})
    assert not in_scope("Brand - Kestrel", definitions)


def test_empty_settings_fall_back_to_safe_values():
    definitions = check_definitions({"campaigns_in_scope": None, "sources": None, "genuine_enquiry": None, "next_week": None, "brand_line": None})
    assert definitions["campaigns_in_scope"] == [] and definitions["next_week"] == [] and definitions["brand_line"] == ""
    assert definitions["genuine_enquiry"]["designation_allowlist"] == [] and definitions["sources"]["website"] == "Website"


def test_every_problem_is_named_in_one_message():
    with pytest.raises(InputError) as caught:
        check_definitions({"rounding": 2.5, "campaigns_in_scope": {"a": 1}, "currency_symbol": ["$"], "genuine_enquiry": "strict"}, "mine.yaml")
    message = str(caught.value)
    assert message.startswith("mine.yaml needs fixing: ")
    for part in ("rounding must be a whole number from 0 to 4", "campaigns_in_scope must be a list of words", "currency_symbol must be text", "genuine_enquiry must be a block of settings"):
        assert part in message


def test_file_that_is_a_list_not_settings(tmp_path):
    path = tmp_path / "definitions.yaml"
    path.write_text("- one\n- two\n", encoding="utf-8")
    with pytest.raises(InputError, match="must be a list of settings"):
        load_definitions(path)


def test_definitions_saved_with_a_byte_order_mark(tmp_path):
    path = tmp_path / "definitions.yaml"
    path.write_bytes(b"\xef\xbb\xbf" + b"currency: EUR\nrounding: 2\n")
    assert load_definitions(path)["currency"] == "EUR"


def test_source_codes_match_however_they_are_typed(definitions):
    for typed in ("google_ads", "Google Ads", "GOOGLE-ADS", " google_ads "):
        assert source_name(typed, definitions) == "Google Ads"
    assert source_name("Trade show", definitions) == "Trade show"


# ---- the optional AI draft ---------------------------------------------------------


class Reply:
    def __init__(self, body, status=200, reason="OK"):
        self._body, self.status_code, self.reason, self.ok = body, status, reason, status < 400

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


@pytest.fixture
def report(definitions):
    return build_report(load_platform_csv(SAMPLES / "google_ads.csv", "google"), load_platform_csv(SAMPLES / "linkedin.csv", "linkedin"),
                        load_enquiries(SAMPLES / "enquiries.csv"), definitions, date(2026, 10, 18))


def answer_with(monkeypatch, reply, sent=None):
    def post(url, headers=None, json=None, timeout=None):
        if sent is not None:
            sent.update(url=url, headers=headers, json=json, timeout=timeout)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(ai.requests, "post", post)


def test_no_key_means_no_call_and_a_note(report):
    notes = []
    assert ai.draft_what_changed(report, notes=notes) is None
    assert notes == ["--ai was passed but neither ANTHROPIC_API_KEY nor GEMINI_API_KEY is set, so the rule based bullets were used."]


def test_claude_reply_becomes_bullets_and_names_the_model_that_answered(report, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    sent = {}
    body = {"model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": "- Spend went up.\n- Clicks went up.\n\n* Three good enquiries."}]}
    answer_with(monkeypatch, Reply(body), sent)
    bullets, source = ai.draft_what_changed(report)
    assert bullets == ["Spend went up.", "Clicks went up.", "Three good enquiries."] and source == "Drafted by claude-opus-5-5"
    assert sent["url"] == "https://api.anthropic.com/v1/messages" and sent["headers"]["x-api-key"] == "test-key"
    assert sent["json"]["model"] == "claude-opus-5-5" and sent["json"]["max_tokens"] >= 4096
    prompt = sent["json"]["messages"][0]["content"]
    assert "Google Ads spend up 19% ($8,092 to $9,663)." in prompt
    # Only computed facts leave the machine: no names, companies or messages from the enquiries file.
    for private in ("Omar Haddad", "Summit Earthworks", "inspection reminders"):
        assert private not in prompt


@pytest.mark.parametrize("body, reason", [
    ({"stop_reason": "refusal", "content": []}, "the model declined to answer"),
    ({"stop_reason": "max_tokens", "content": [{"type": "text", "text": "- Spend went"}]}, "the reply was cut short"),
    ({"stop_reason": "end_turn", "content": [{"type": "text", "text": "   "}]}, "the reply had no bullets"),
])
def test_claude_replies_that_cannot_be_used_fall_back_with_the_reason(report, monkeypatch, body, reason):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    answer_with(monkeypatch, Reply(body))
    notes = []
    assert ai.draft_what_changed(report, notes=notes) is None
    assert notes == [f"AI draft skipped: {reason}. The rule based bullets were used."]


def test_an_error_from_the_service_is_reported_without_the_key(report, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-test-key")
    answer_with(monkeypatch, Reply({"error": {"message": "invalid x-api-key"}}, status=401, reason="Unauthorized"))
    notes = []
    assert ai.draft_what_changed(report, notes=notes) is None
    assert notes == ["AI draft skipped: HTTP 401: invalid x-api-key. The rule based bullets were used."]
    assert "secret-test-key" not in notes[0]


def test_no_network_falls_back(report, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    answer_with(monkeypatch, ai.requests.ConnectionError("no route to host"))
    notes = []
    assert ai.draft_what_changed(report, notes=notes) is None
    assert notes == ["AI draft skipped: could not reach the service (ConnectionError). The rule based bullets were used."]


def test_gemini_reply_skips_thought_parts(report, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    sent = {}
    body = {"modelVersion": "gemini-3.5-flash-lite", "candidates": [{"content": {"parts": [{"text": "planning", "thought": True}, {"text": "- Spend went up.\n- Clicks went up."}]}}]}
    answer_with(monkeypatch, Reply(body), sent)
    bullets, source = ai.draft_what_changed(report)
    assert bullets == ["Spend went up.", "Clicks went up."] and source == "Drafted by gemini-3.5-flash-lite"
    assert sent["url"].endswith("/models/gemini-3.5-flash-lite:generateContent") and sent["headers"]["x-goog-api-key"] == "test-key"
    assert "test-key" not in sent["url"]


def test_gemini_reply_with_no_candidates_falls_back(report, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    answer_with(monkeypatch, Reply({"promptFeedback": {"blockReason": "OTHER"}}))
    notes = []
    assert ai.draft_what_changed(report, notes=notes) is None and "the model returned no answer" in notes[0]


def test_model_can_be_changed_without_editing_the_code(report, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "some-newer-model")
    sent = {}
    answer_with(monkeypatch, Reply({"candidates": [{"content": {"parts": [{"text": "- One."}]}}]}), sent)
    _, source = ai.draft_what_changed(report)
    assert "/models/some-newer-model:generateContent" in sent["url"] and source == "Drafted by some-newer-model"


def test_a_long_draft_is_cut_to_eight_bullets(report, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    answer_with(monkeypatch, Reply({"candidates": [{"content": {"parts": [{"text": "\n".join(f"- Bullet {n}." for n in range(20))}]}}]}))
    bullets, _ = ai.draft_what_changed(report)
    assert len(bullets) == 8


def test_keys_can_come_from_a_file_and_never_override_the_environment(tmp_path, monkeypatch):
    keys = tmp_path / "keys.txt"
    keys.write_text('# comment\nGEMINI_API_KEY="from-file"\nexport ANTHROPIC_MODEL=from-file-model\nEMPTY=\nnot a setting\n', encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_MODEL", "from-environment")
    monkeypatch.delenv("EMPTY", raising=False)
    import os

    assert ai.load_env_file(keys) == ["GEMINI_API_KEY"]
    assert os.environ["GEMINI_API_KEY"] == "from-file" and os.environ["ANTHROPIC_MODEL"] == "from-environment" and "EMPTY" not in os.environ
    assert ai.load_env_file(tmp_path / "missing.txt") == []
    monkeypatch.delenv("GEMINI_API_KEY")


def test_ai_draft_reaches_the_slide_and_the_markdown(tmp_path, capsys, monkeypatch):
    from tests.conftest import run_cli, slide_texts

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    answer_with(monkeypatch, Reply({"modelVersion": "gemini-3.5-flash-lite", "candidates": [{"content": {"parts": [{"text": "- Spend went up on both platforms."}]}}]}))
    code, _, err = run_cli(capsys, "demo", "--out", tmp_path)
    assert code == 0 and "Drafted by" not in (tmp_path / "report.md").read_text(encoding="utf-8")  # the demo never uses AI
    code, _, err = run_cli(capsys, "build", "--google", SAMPLES / "google_ads.csv", "--enquiries", SAMPLES / "enquiries.csv", "--week-ending", "2026-10-18", "--out", tmp_path, "--ai")
    assert code == 0 and err == ""
    markdown = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "_Drafted by gemini-3.5-flash-lite_" in markdown and "- Spend went up on both platforms." in markdown
    changed = slide_texts(tmp_path / "weekly-report-2026-10-18.pptx")[4]
    assert "Drafted by gemini-3.5-flash-lite" in changed and "Spend went up on both platforms." in changed
