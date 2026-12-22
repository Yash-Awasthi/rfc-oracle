import json

import joblib
import pandas as pd
import pytest
from conftest import DOC, day, revision
from test_cli import FakeForecaster

from rfc_oracle import publish
from rfc_oracle.download import read_table
from rfc_oracle.snapshots import History


class FakeModel(FakeForecaster):
    def predict(self, rows):
        chance, _ = super().predict(rows)
        return chance, pd.DataFrame({"direct_recent": chance, "path_recent": chance})


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "model.joblib"
    joblib.dump(FakeModel(), path)
    return path


def test_publish_writes_a_dated_file_once(raw, model, tmp_path):
    site = tmp_path / "site"
    publish.publish(raw, model, site, day("2015-07-01"))
    table = pd.read_csv(site / "forecasts" / "2015-07-01.csv")
    assert set(table["name"]) == {"draft-bob-lost", "draft-ietf-quic-idea"}
    before = (site / "forecasts" / "2015-07-01.csv").read_bytes()
    with pytest.raises(FileExistsError):
        publish.publish(raw, model, site, day("2015-07-01"))
    assert (site / "forecasts" / "2015-07-01.csv").read_bytes() == before


def test_track_record_counts_only_rfcs_published_after_the_forecast(raw, model, tmp_path):
    site = tmp_path / "site"
    publish.publish(raw, model, site, day("2015-07-01"))
    early = publish.track_record(site / "forecasts", History(raw), day("2015-08-01"))[0]
    later = publish.track_record(site / "forecasts", History(raw), day("2015-10-01"))[0]
    final = publish.track_record(site / "forecasts", History(raw), day("2017-07-01"))[0]
    assert (early["rfcs_so_far"], later["rfcs_so_far"]) == (0, 1)
    assert "brier" not in later
    assert final["final"]
    assert final["brier"] == pytest.approx((0.75**2 + 0.25**2) / 2)
    assert json.loads((site / "summary.json").read_text())["latest"] == "2015-07-01.csv"


def test_update_adds_new_rows_and_replaces_links(raw, monkeypatch):
    new = revision(500, "draft-new-one", "00", "2015-06-30")
    link = {"id": 40, "source": DOC.format("draft-ietf-quic-idea"), "target": DOC.format("rfc1")}

    def fake_fetch(endpoint, params):
        if params.get("type") == "new_revision":
            return {"objects": [new] if params["id__gt"] < 500 else []}
        return {"objects": [link] if endpoint == "relateddocument" else []}

    monkeypatch.setattr(publish, "fetch", fake_fetch)
    monkeypatch.setattr(publish, "APPENDED", ["new_revision"])
    publish.update(raw)
    publish.update(raw)
    names = [row["doc"] for row in read_table(raw, "new_revision")]
    assert names.count(DOC.format("draft-new-one")) == 1
    assert [row["id"] for row in read_table(raw, "became_rfc")] == [40]


def test_update_refuses_to_drop_most_links(raw, monkeypatch):
    monkeypatch.setattr(publish, "fetch", lambda endpoint, params: {"objects": []})
    monkeypatch.setattr(publish, "APPENDED", [])
    with pytest.raises(RuntimeError, match="refusing to replace"):
        publish.update(raw)
    assert read_table(raw, "became_rfc")
