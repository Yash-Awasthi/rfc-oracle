import gzip
import json

import pytest
from conftest import day

from rfc_oracle.discussion import features, load_messages, visible_at


def mail(number, subject, when, parent="", sender="ann", received=None):
    received = received or f"{when[8:]}-{'JanFebMar'[int(when[5:7]) * 3 - 3 :][:3]}-{when[:4]}"
    return {
        "id": f"<{number}>",
        "uid": number,
        "parent": f"<{parent}>" if parent else "",
        "subject": subject,
        "sender": sender,
        "date": f"{when}T00:00:00+00:00",
        "received": f"{received} 01:00:00 +0000",
    }


@pytest.fixture
def folder(tmp_path):
    lists = {
        "quic": [
            mail(1, "WGLC for draft-ietf-quic-idea-03", "2015-01-10"),
            mail(2, "Re: a changed subject", "2015-01-12", parent=1, sender="bob"),
            mail(3, "I-D Action: draft-ietf-quic-idea-04.txt", "2015-01-20"),
            mail(4, "Unrelated", "2015-01-21"),
            mail(5, "draft-ann-quic-idea adoption", "2015-03-01", sender="cat"),
        ],
        "tls": [mail(1, "WGLC for draft-ietf-quic-idea-03", "2015-01-10")],
    }
    for name, rows in lists.items():
        with gzip.open(tmp_path / f"{name}.jsonl.gz", "wt", encoding="utf-8") as handle:
            handle.writelines(json.dumps(row) + "\n" for row in rows)
    return tmp_path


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
