import gzip
import json
from datetime import timedelta

import pandas as pd
import pytest
from conftest import day, revision, state_change

from rfc_oracle.download import read_table
from rfc_oracle.revivals import dormant_spells
from rfc_oracle.snapshots import History, add_months, build, check_leakage


@pytest.fixture
def history(raw):
    return History(raw)


def test_replaced_draft_is_not_a_row_after_adoption(history):
    assert "draft-ann-quic-idea" in history.rows_at(day("2014-07-01"))
    later = history.rows_at(day("2015-01-01"))
    assert "draft-ann-quic-idea" not in later
    assert later["draft-ietf-quic-idea"]["revisions"] == 4
    assert later["draft-ietf-quic-idea"]["ancestors"] == 1


def test_original_draft_gets_credit_for_its_successors_rfc(history):
    published = history.rfc_after("draft-ann-quic-idea", day("2014-07-01"), day("2016-07-01"))
    assert published == day("2015-09-01")


def test_published_draft_is_dropped(history):
    assert "draft-ietf-quic-idea" not in history.rows_at(day("2016-01-01"))


def test_states_over_time(history):
    assert history.state_at("draft-bob-lost", day("2014-07-01")) == "individual"
    assert history.state_at("draft-bob-lost", day("2015-01-01")) == "dormant"
    assert history.state_at("draft-bob-lost", day("2015-07-01")) == "individual"
    assert history.state_at("draft-ietf-quic-idea", day("2015-07-01")) == "iesg"


def test_stage_features_only_use_past_events(history):
    before = history.rows_at(day("2014-12-04"))["draft-ietf-quic-idea"]
    after = history.rows_at(day("2015-01-01"))["draft-ietf-quic-idea"]
    assert before["wg_stage"] is None
    assert after["wg_stage"] == 5
    assert after["iesg_stage"] == 0


def test_repeated_revision_event_keeps_first_date(history):
    assert history.revisions["draft-ietf-quic-idea"] == [day("2014-08-01"), day("2014-12-01")]


def test_labels_are_blank_when_not_yet_observable(history):
    table = build(history, day("2015-10-01")).set_index(["name", "cutoff"])
    row = table.loc[("draft-bob-lost", day("2015-01-01"))]
    assert row["state_1"] == "individual"
    assert pd.isna(row["state_2"])
    assert pd.isna(row["rfc_24m"])


@pytest.mark.parametrize("when", ["2014-07-01", "2015-01-01", "2015-07-01"])
def test_features_do_not_change_when_the_future_is_deleted(raw, history, when):
    assert check_leakage(raw, history, day(when)) > 0


def test_leakage_check_detects_a_leak(raw, history):
    history.revisions["draft-bob-lost"].insert(0, day("2013-01-01"))
    with pytest.raises(AssertionError, match="use later data"):
        check_leakage(raw, history, day("2014-07-01"))


def test_old_first_versions_are_ignored(raw):
    row = {"id": 1, "time": "2014-02-01T00:00:00Z", "title": "T", "abstract": "A b", "pages": 3}
    rows = [row | {"name": "draft-ann-quic-idea"}, row | {"id": 2, "name": "draft-old-one"}]
    with gzip.open(raw / "first_version" / "0000000.json.gz", "wt", encoding="utf-8") as handle:
        json.dump(rows, handle)
    with gzip.open(raw / "new_revision" / "0001000.json.gz", "wt", encoding="utf-8") as handle:
        json.dump([revision(9, "draft-old-one", "00", "2011-12-01")], handle)
    assert set(History(raw).first_version) == {"draft-ann-quic-idea"}


def test_dormant_spells():
    start = day("2020-01-01")

    def at(days):
        return start + timedelta(days=days)

    assert dormant_spells([at(0)]) == [(at(185), None)]
    assert dormant_spells([at(0), at(300)]) == [(at(185), at(300)), (at(485), None)]
    assert dormant_spells([at(0), at(100)], published=at(150)) == []
    assert dormant_spells([at(0)], published=at(400), iesg=at(100)) == []


def test_add_months_crosses_years():
    assert add_months(day("2020-07-01"), 6) == day("2021-01-01")
    assert add_months(day("2020-07-01"), 24) == day("2022-07-01")


def test_stream_states_are_read_only_up_to_the_cutoff(raw):
    events = [
        state_change(60, "draft-bob-lost", "draft-stream-ise", "Submission Received", "2015-04-01"),
        state_change(61, "draft-bob-lost", "draft-stream-ise", "In ISE Review", "2015-05-01"),
    ]
    history = History(raw, extra={"changed_state": [*history_rows(raw), *events]})
    before = history.context("draft-bob-lost", day("2015-03-01"))
    between = history.context("draft-bob-lost", day("2015-04-11"))
    after = history.context("draft-bob-lost", day("2015-06-01"))
    assert before["stream_kind"] is None
    assert (between["stream_stage"], between["days_in_stream_stage"]) == (1, 10)
    assert (after["stream_kind"], after["stream_stage"]) == (1, 3)


def history_rows(raw):
    return read_table(raw, "changed_state")
