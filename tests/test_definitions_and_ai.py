"""The definitions file is checked before anything is counted, and the optional AI draft can never break a run."""

import os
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


# ---- the .env file: four names only, nothing written to the environment ------------

ENV_FILE = """# comment
GEMINI_API_KEY="from-file"
export ANTHROPIC_MODEL=from-file-model
HTTPS_PROXY=http://proxy.invalid:8080
HTTP_PROXY=http://proxy.invalid:8080
PYTHONPATH=/somewhere/else
ANTHROPIC_BASE_URL=https://elsewhere.invalid
REQUESTS_CA_BUNDLE=/somewhere/else.pem
PATH=/somewhere/else
EMPTY=
GEMINI_MODEL=
not a setting
"""


def test_env_file_gives_only_the_four_settings_and_leaves_the_environment_alone(tmp_path):
    env_file = tmp_path / "settings.txt"
    env_file.write_text(ENV_FILE, encoding="utf-8")
    before = dict(os.environ)
    assert ai.read_env_file(env_file) == {"GEMINI_API_KEY": "from-file", "ANTHROPIC_MODEL": "from-file-model"}
    assert ai.read_settings(env_file) == {"GEMINI_API_KEY": "from-file", "ANTHROPIC_MODEL": "from-file-model"}
    assert dict(os.environ) == before  # not the unlisted names, and not the listed ones either
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "PYTHONPATH", "ANTHROPIC_BASE_URL", "REQUESTS_CA_BUNDLE"):
        assert os.environ.get(name) == before.get(name)
    assert "GEMINI_API_KEY" not in os.environ
    assert ai.read_env_file(tmp_path / "missing.txt") == {}


def test_the_environment_wins_over_the_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / "settings.txt"
    env_file.write_text(ENV_FILE, encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_MODEL", "from-environment")
    monkeypatch.setenv("GEMINI_API_KEY", "   ")  # blank in the environment counts as not set
    assert ai.read_settings(env_file) == {"GEMINI_API_KEY": "from-file", "ANTHROPIC_MODEL": "from-environment"}


def test_a_run_with_an_env_file_in_the_folder_uses_its_key_and_nothing_else(tmp_path, capsys, monkeypatch):
    from tests.conftest import run_cli

    (tmp_path / ".env").write_text(ENV_FILE.replace("GEMINI_MODEL=", "GEMINI_MODEL=some-newer-model"), encoding="utf-8")  # the tests run in tmp_path
    before = dict(os.environ)
    sent = {}
    answer_with(monkeypatch, Reply({"candidates": [{"content": {"parts": [{"text": "- Spend went up."}]}}]}), sent)
    code, out, err = run_cli(capsys, "build", "--google", SAMPLES / "google_ads.csv", "--enquiries", SAMPLES / "enquiries.csv", "--week-ending", "2026-10-18", "--out", "out", "--ai")
    assert code == 0 and err == ""
    assert sent["headers"]["x-goog-api-key"] == "from-file" and "/models/some-newer-model:generateContent" in sent["url"]
    assert "Drafted by some-newer-model" in (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert dict(os.environ) == before
    assert "from-file" not in out + err


BAD_MODEL_NAMES = ["../../v1beta/tunedModels/other", "gemini 3", "gemini-3.5-flash-lite:streamGenerateContent?alt=sse", "a/b", "model#x", "name\nx-extra: 1", "x" * 101, "caf" + chr(0xE9)]


@pytest.mark.parametrize("bad", BAD_MODEL_NAMES)
@pytest.mark.parametrize("key_name, model_name, default", [("GEMINI_API_KEY", "GEMINI_MODEL", "gemini-3.5-flash-lite"), ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "claude-opus-5-5")])
def test_a_bad_model_name_is_turned_down_before_any_request(report, monkeypatch, bad, key_name, model_name, default):
    monkeypatch.setenv(key_name, "test-key")
    monkeypatch.setenv(model_name, bad)
    notes = []
    # requests.post is blocked by the fixture in conftest, so reaching it would fail this test.
    assert ai.draft_what_changed(report, notes=notes) is None
    assert notes == [f"AI draft skipped: {model_name} is not a model name. Use letters, digits, dots and hyphens only, for example {default}. The rule based bullets were used."]
    assert bad not in notes[0]


def test_a_bad_model_name_in_the_env_file_is_turned_down_too(report, tmp_path):
    env_file = tmp_path / "settings.txt"
    env_file.write_text("GEMINI_API_KEY=test-key\nGEMINI_MODEL=../other:generateContent\n", encoding="utf-8")
    notes = []
    assert ai.draft_what_changed(report, notes=notes, env_file=env_file) is None
    assert notes[0].startswith("AI draft skipped: GEMINI_MODEL is not a model name.")


def test_model_name_rule():
    for good in ("claude-opus-5-5", "gemini-3.5-flash-lite", "gemini-2.5-flash-preview-09-2025", "A1"):
        assert ai.valid_model_name(good)
    for bad in BAD_MODEL_NAMES + ["", None, 5]:
        assert not ai.valid_model_name(bad)


@pytest.mark.parametrize("key_name", ["ANTHROPIC_API_KEY", "GEMINI_API_KEY"])
def test_a_key_the_service_repeats_in_its_error_is_cut_out(report, monkeypatch, key_name):
    monkeypatch.setenv(key_name, "secret-test-key-123")
    answer_with(monkeypatch, Reply({"error": {"message": "API key secret-test-key-123 is not valid"}}, status=400, reason="Bad Request"))
    notes = []
    assert ai.draft_what_changed(report, notes=notes) is None
    assert notes == ["AI draft skipped: HTTP 400: API key [key hidden] is not valid. The rule based bullets were used."]


def test_a_key_never_reaches_the_screen_the_slides_or_the_markdown(tmp_path, capsys, monkeypatch):
    from tests.conftest import run_cli, slide_texts

    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-test-key-123")
    reply = {"model": "secret-test-key-123", "stop_reason": "end_turn", "content": [{"type": "text", "text": "- The key is secret-test-key-123."}]}
    answer_with(monkeypatch, Reply(reply))
    code, out, err = run_cli(capsys, "build", "--google", SAMPLES / "google_ads.csv", "--enquiries", SAMPLES / "enquiries.csv", "--week-ending", "2026-10-18", "--out", tmp_path, "--ai")
    everything = out + err + (tmp_path / "report.md").read_text(encoding="utf-8") + "\n".join(slide_texts(tmp_path / "weekly-report-2026-10-18.pptx"))
    assert code == 0 and "secret-test-key-123" not in everything and "The key is [key hidden]." in everything


def test_an_odd_model_name_in_the_reply_is_not_put_on_the_slide(report, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    answer_with(monkeypatch, Reply({"modelVersion": "<b>not a model</b>", "candidates": [{"content": {"parts": [{"text": "- One."}]}}]}))
    assert ai.draft_what_changed(report) == (["One."], "Drafted by gemini-3.5-flash-lite")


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
