from conftest import day

from rfc_oracle.discussion import features, load_messages, visible_at


def test_replies_count_and_automatic_or_repeated_messages_do_not(folder):
    messages = load_messages(folder)
    result = features(messages, {"draft-ietf-quic-idea"}, day("2015-02-01"))
    assert result["mail_total"] == 2
    assert result["mail_people"] == 2
    assert result["mail_threads_365d"] == 1
    assert result["mail_replies_365d"] == 1
    assert result["mail_last_call_days"] == 21


def test_later_messages_are_invisible(folder):
    messages = load_messages(folder)
    names = {"draft-ietf-quic-idea", "draft-ann-quic-idea"}
    assert features(messages, names, day("2015-01-11"))["mail_total"] == 1
    assert features(messages, names, day("2015-02-01"))["mail_adoption"] == 0
    assert features(messages, names, day("2015-03-02"))["mail_adoption"] == 1


def test_no_discussion_gives_zero_counts_and_blank_days():
    result = features({}, {"draft-x-y"}, day("2015-01-01"))
    assert result["mail_total"] == 0
    assert result["mail_days_since"] is None


def test_visible_time_uses_the_later_date_except_for_imported_archives():
    assert visible_at("2015-01-01T00:00:00+00:00", "03-Jan-2015 00:00:00 +0000") == day(
        "2015-01-03"
    )
    assert visible_at("2015-01-09T00:00:00+00:00", "03-Jan-2015 00:00:00 +0000") == day(
        "2015-01-09"
    )
    assert visible_at("2005-01-01T00:00:00+00:00", "03-Jan-2015 00:00:00 +0000") == day(
        "2005-01-01"
    )
    assert visible_at(None, "03-Jan-2015 00:00:00 +0000") is None
