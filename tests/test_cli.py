import json
import sys

import joblib
import numpy as np
import pandas as pd
import pytest
from conftest import DOC, day, revision

from rfc_oracle import cli
from rfc_oracle.snapshots import History

NOW = day("2015-07-01")


class FakeForecaster:
    def __init__(self):
        self.as_of = NOW
        self.recent_rates = {"individual": 0.05, "adopted": 0.3, "iesg": 0.8, "dormant": 0.01}

    def predict(self, rows):
        return np.full(len(rows), 0.25), pd.DataFrame({"a": [0.2] * len(rows), "b": 0.3})

    def drivers(self, rows):
        return pd.DataFrame({"revisions": [0.5] * len(rows), "silence_days": -0.9})


@pytest.fixture
def live(monkeypatch):
    """Replace the network with fixed rows; tests may add to them."""
    tables = {"drafts": [{"id": 1, "name": "draft-bob-lost"}]}
    monkeypatch.setattr(cli, "fetch_live", lambda names: tables)
    return tables


def test_forecast_reports_chance_and_strongest_driver_first(raw, live):
    result = cli.forecast(["draft-bob-lost"], FakeForecaster(), raw, NOW)["draft-bob-lost"]
    assert result["rfc_within_24_months"] == 0.25
    assert result["model_range"] == [0.2, 0.3]
    assert result["state"] == "individual"
    assert result["drivers"][0] == {
        "feature": "days since last revision",
        "value": 122,
        "effect": "lowers",
    }


def test_live_revision_is_used(raw, live):
    live["new_revision"] = [revision(99, "draft-bob-lost", "02", "2015-06-21")]
    result = cli.forecast(["draft-bob-lost"], FakeForecaster(), raw, NOW)["draft-bob-lost"]
    assert result["drivers"][0]["value"] == 10


@pytest.mark.parametrize(
    ("name", "now", "message"),
    [
        ("draft-nobody-nothing", "2015-07-01", "not found"),
        ("draft-ann-quic-idea", "2015-07-01", "replaced by draft-ietf-quic-idea"),
        ("draft-ietf-quic-idea", "2016-01-01", "already an RFC, published 2015-09-01"),
        ("draft-bob-lost", "2018-01-01", "untouched for"),
    ],
)
def test_drafts_outside_the_models_scope_are_refused(raw, live, name, now, message):
    if name != "draft-nobody-nothing":
        live["drafts"].append({"id": 2, "name": name})
    result = cli.forecast([name], FakeForecaster(), raw, day(now))
    assert message in result[name]["error"]


def test_extra_rows_override_downloaded_ones(raw):
    changed = revision(5, "draft-bob-lost", "00", "2014-01-12")
    history = History(raw, extra={"new_revision": [changed]})
    assert history.revisions["draft-bob-lost"][0] == day("2014-01-12")


def test_command_cleans_names_and_prints_json(raw, live, tmp_path, monkeypatch, capsys):
    model = tmp_path / "model.joblib"
    joblib.dump(FakeForecaster(), model)
    listing = tmp_path / "names.txt"
    listing.write_text("Draft-Bob-Lost-01.txt\ndraft-bob-lost\n", encoding="utf-8")
    arguments = ["--file", str(listing), "--json", "--raw", str(raw), "--model", str(model)]
    monkeypatch.setattr(sys, "argv", ["rfc-oracle", *arguments])
    with pytest.raises(SystemExit):
        cli.main()
    assert list(json.loads(capsys.readouterr().out)) == ["draft-bob-lost"]


def test_live_lookup_follows_links_and_drops_the_time_limit(monkeypatch):
    calls = []

    def fake_fetch(endpoint, params):
        calls.append((endpoint, params))
        rows = []
        if params.get("relationship") == "replaces" and "source__name" in params:
            link = {"source": DOC.format("draft-ietf-x-y"), "target": DOC.format("draft-ann-x-y")}
            rows = [{"id": 1} | link]
        return {"objects": rows}

    monkeypatch.setattr(cli, "fetch", fake_fetch)
    cli.fetch_live(["draft-ietf-x-y"])
    asked = {p["doc__name"] for e, p in calls if p.get("type") == "new_revision"}
    assert asked == {"draft-ietf-x-y", "draft-ann-x-y"}
    assert not any("time__lt" in params for _, params in calls)
