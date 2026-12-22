import gzip
import json
from datetime import UTC, datetime

import pytest

from rfc_oracle.download import TABLES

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
