import gzip
import json
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from rfc_oracle.download import TABLES
from rfc_oracle.revivals import dormant_spells
from rfc_oracle.snapshots import History, add_months, build, check_leakage

DOC = "/api/v1/doc/document/{}/"


def day(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def revision(number, name, rev, when):
    return {"id": number, "doc": DOC.format(name), "rev": rev, "time": f"{when}T00:00:00Z"}


def state_change(number, name, kind, stage, when):
    return {
        "id": number,
        "doc": DOC.format(name),
        "time": f"{when}T00:00:00Z",
        "desc": f"State changed to <b>{stage}::Sub</b> from other",
        "state_type": f"/api/v1/doc/statetype/{kind}/",
    }


@pytest.fixture
def raw(tmp_path):
    """An individual draft adopted as a WG draft and published, plus one that lapses and returns."""
    tables = {name: [] for name in TABLES}
    tables["new_revision"] = [
        revision(1, "draft-ann-quic-idea", "00", "2014-02-01"),
        revision(2, "draft-ann-quic-idea", "01", "2014-05-01"),
        revision(3, "draft-ietf-quic-idea", "00", "2014-08-01"),
        revision(4, "draft-ietf-quic-idea", "01", "2014-12-01"),
        revision(5, "draft-bob-lost", "00", "2014-01-10"),
        revision(6, "draft-bob-lost", "01", "2015-03-01"),
        revision(7, "charter-ietf-quic", "00", "2014-01-01"),
        revision(8, "draft-ietf-quic-idea", "01", "2015-01-20"),
    ]
    tables["changed_state"] = [
        state_change(
            20, "draft-ietf-quic-idea", "draft-stream-ietf", "In WG Last Call", "2014-12-05"
        ),
        state_change(21, "draft-ietf-quic-idea", "draft-iesg", "AD Evaluation", "2015-02-01"),
        state_change(22, "draft-ietf-quic-idea", "draft-iesg", "RFC Ed Queue", "2015-06-01"),
    ]
    tables["published_rfc"] = [
        {"id": 30, "doc": DOC.format("rfc9999"), "time": "2015-09-01T00:00:00Z"}
    ]
    tables["became_rfc"] = [
        {"id": 31, "source": DOC.format("draft-ietf-quic-idea"), "target": DOC.format("rfc9999")}
    ]
    tables["replaces"] = [
        {
            "id": 32,
            "source": DOC.format("draft-ietf-quic-idea"),
            "target": DOC.format("draft-ann-quic-idea"),
        }
    ]
    for name, rows in tables.items():
        (tmp_path / name).mkdir()
        with gzip.open(tmp_path / name / "0000000.json.gz", "wt", encoding="utf-8") as handle:
            json.dump(rows, handle)
    return tmp_path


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
