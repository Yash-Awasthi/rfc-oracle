import base64

import numpy as np
import pandas as pd
from conftest import day

from rfc_oracle.compare import change
from rfc_oracle.mail import parse
from rfc_oracle.mail_text import clean, latest, plain_text


def test_header_parsing_hashes_the_sender_and_finds_the_parent():
    row = parse(
        b"Date: Mon, 05 Jan 2015 10:00:00 +0000\r\nFrom: Ann <Ann@Example.org>\r\n"
        b"Subject: =?utf-8?q?Caf=C3=A9?= draft-x-y\r\nMessage-ID: <2@x>\r\n"
        b"References: <0@x> <1@x>\r\n\r\n"
    )
    assert row["date"] == "2015-01-05T10:00:00+00:00"
    assert row["subject"] == "Café draft-x-y"
    assert row["parent"] == "<1@x>"
    assert "example" not in row["sender"]
    assert row["sender"] == parse(b"From: ann@example.org\r\n\r\n")["sender"]


def test_unreadable_date_becomes_blank():
    assert parse(b"Date: yesterday\r\n\r\n")["date"] is None


def test_clean_drops_quotes_signature_and_addresses():
    text = "On Monday Ann wrote:\n> I object\nI support this, see bob@x.org\n-- \nBob\nAcme Inc"
    assert clean(text) == "I support this, see"


def test_plain_text_is_read_from_multipart_and_encoded_messages():
    body = (
        b"--b\r\nContent-Type: text/html\r\n\r\n<p>no</p>\r\n"
        b"--b\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nyes\r\n--b--\r\n"
    )
    header = b'Content-Type: multipart/alternative; boundary="b"\r\n\r\n'
    assert plain_text(header, body).strip() == "yes"
    header = b"Content-Type: text/plain\r\nContent-Transfer-Encoding: base64\r\n\r\n"
    assert plain_text(header, base64.b64encode(b"hello there")) == "hello there"


def test_latest_messages_are_newest_first_and_never_from_the_future():
    dates = ["2013-01-01", "2014-06-01", "2014-09-01", "2015-02-01"]
    messages = {"draft-x-y": [[day(d), "ann", d] for d in dates]}
    found = latest(messages, {"draft-x-y"}, day("2015-01-01"))
    assert [m[2] for m in found] == ["2014-09-01", "2014-06-01"]
    assert len(latest(messages, {"draft-x-y"}, day("2015-01-01"), count=1)) == 1


def test_change_interval_contains_the_mean_and_respects_families():
    difference = np.tile([-1.0, 1.0], 50)
    separate = change(difference, pd.Series(range(100)))
    grouped = change(difference, pd.Series([0, 1] * 50))
    assert separate[0] == 0
    assert separate[1] < 0 < separate[2]
    assert grouped[2] - grouped[1] > separate[2] - separate[1]
