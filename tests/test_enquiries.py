from datetime import date

from weekly_report.enquiries import classify, enquiries_in_words, judge


def enquiry(designation="Fleet Director", message="Can we get a demo for our fleet of 200 trucks?", **extra):
    base = {"date": date(2026, 10, 13), "name": "A Person", "company": "Example Haulage", "designation": designation, "message": message, "source": "website"}
    base.update(extra)
    return base


def test_buyer_role_asking_about_product_is_genuine(definitions):
    genuine, reason = judge(enquiry(), definitions)
    assert genuine is True
    assert "buyer role" in reason


def test_job_seeker_is_rejected_even_with_a_good_title(definitions):
    genuine, reason = judge(enquiry(designation="Operations Director", message="Any job openings for fleet managers? Resume attached."), definitions)
    assert genuine is False
    assert "job" in reason


def test_vendor_pitch_is_rejected(definitions):
    genuine, _ = judge(enquiry(designation="Founder", message="We can help you with seo services for your fleet software site."), definitions)
    assert genuine is False


def test_message_about_nothing_we_sell_is_rejected(definitions):
    genuine, reason = judge(enquiry(message="Hello, please call me back."), definitions)
    assert genuine is False
    assert "does not mention" in reason


def test_missing_designation_is_rejected_when_required(definitions):
    genuine, reason = judge(enquiry(designation=""), definitions)
    assert genuine is False
    assert "no designation" in reason


def test_non_buyer_designation_is_rejected(definitions):
    genuine, reason = judge(enquiry(designation="Driver"), definitions)
    assert genuine is False
    assert "not a buyer role" in reason


def test_designation_match_is_whole_word(definitions):
    # "leader" should not match the allowlisted word "lead"
    genuine, _ = judge(enquiry(designation="Cheerleader"), definitions)
    assert genuine is False
    genuine, _ = judge(enquiry(designation="Team Lead, Maintenance"), definitions)
    assert genuine is True


def test_designation_rule_can_be_switched_off(definitions):
    definitions["genuine_enquiry"]["designation_required"] = False
    genuine, _ = judge(enquiry(designation=""), definitions)
    assert genuine is True


def test_classify_adds_fields_without_mutating_input(definitions):
    rows = [enquiry(), enquiry(designation="Student", message="assignment on fleet software")]
    out = classify(rows, definitions)
    assert [r["genuine"] for r in out] == [True, False]
    assert "genuine" not in rows[0]


def test_words_never_show_a_zero_column():
    assert enquiries_in_words(0, 0) == "No genuine enquiries this week, and none last week."
    assert enquiries_in_words(0, 2) == "No genuine enquiries this week. Last week had 2."
    assert enquiries_in_words(1, 0) == "1 genuine enquiry this week. Last week had none."
    assert enquiries_in_words(3, 2) == "3 genuine enquiries this week, 2 last week."
