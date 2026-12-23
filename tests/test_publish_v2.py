import json
from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
import pytest
from conftest import day
from scipy.special import expit
from test_publish import FakeModel

from rfc_oracle import publish, publish_v2
from rfc_oracle.discussion import load_messages
from rfc_oracle.forecaster import Forecaster
from rfc_oracle.snapshots import History

NOW = day("2015-03-05")


class FakeReader:
    def score(self, texts):
        self.texts = texts
        return pd.DataFrame({"reader_rfc_4": np.full(len(texts), 0.5)})


def fake_fetch(needed):
    keys = [(name, uid) for name, uids in needed.items() for uid in uids]
    return dict.fromkeys(keys, "a subject"), dict.fromkeys(keys, "a body")


def test_drafts_without_discussion_stay_blank(raw, folder):
    reader = FakeReader()
    describe = publish_v2.describer(load_messages(folder), History(raw), reader, NOW, fake_fetch)
    frame = pd.DataFrame(
        {"name": ["draft-none-at-all", "draft-ietf-quic-idea"], "state": ["individual", "adopted"]}
    )
    result = describe(frame).set_index("name")
    assert np.isnan(result.loc["draft-none-at-all", "reader_rfc_4"])
    assert result.loc["draft-none-at-all", "mail_total"] == 0
    assert result.loc["draft-ietf-quic-idea", "reader_rfc_4"] == 0.5
    assert len(reader.texts) == 1
    assert "a body" in reader.texts[0]


def test_unreadable_messages_stop_the_forecast(raw, folder):
    describe = publish_v2.describer(
        load_messages(folder), History(raw), FakeReader(), NOW, lambda needed: ({}, {})
    )
    frame = pd.DataFrame({"name": ["draft-ietf-quic-idea"], "state": ["adopted"]})
    with pytest.raises(RuntimeError, match="could not be read"):
        describe(frame)


def test_version_2_leaves_version_1_files_alone(raw, tmp_path):
    model, site = tmp_path / "model.joblib", tmp_path / "site"
    joblib.dump(FakeModel(), model)
    publish.publish(raw, model, site, day("2015-07-01"))
    before = {p: p.read_bytes() for p in site.rglob("*") if p.is_file()}
    publish.publish(raw, model, site, day("2015-07-01"), "_v2", lambda frame: frame)
    assert all(p.read_bytes() == content for p, content in before.items())
    assert (site / "forecasts_v2" / "2015-07-01.csv").exists()
    summary = json.loads((site / "summary_v2.json").read_text())
    assert summary["record"][0]["date"] == "2015-07-01"


def test_a_failed_description_publishes_nothing(raw, tmp_path):
    model, site = tmp_path / "model.joblib", tmp_path / "site"
    joblib.dump(FakeModel(), model)

    def fail(frame):
        raise RuntimeError("archive down")

    with pytest.raises(RuntimeError):
        publish.publish(raw, model, site, day("2015-07-01"), "_v2", fail)
    assert not list((site / "forecasts_v2").iterdir())
    assert not (site / "summary_v2.json").exists()


def test_forecaster_remembers_extra_features():
    assert Forecaster(("mail_total",)).extra == ["mail_total"]
    assert Forecaster().extra == []


def test_versions_share_one_description(raw, tmp_path):
    model, site, calls = tmp_path / "model.joblib", tmp_path / "site", []
    joblib.dump(FakeModel(), model)
    names = set(History(raw).rows_at(day("2015-07-01")))

    def describe(frame):
        calls.append(1)
        return frame

    models = {"_v2": model, "_v3": model}
    publish_v2.publish_each(models, raw, site, day("2015-07-01"), names, describe)
    assert len(calls) == 1
    assert (site / "forecasts_v3" / "2015-07-01.csv").exists()


def test_different_drafts_publish_nothing(raw, tmp_path):
    model, site = tmp_path / "model.joblib", tmp_path / "site"
    joblib.dump(FakeModel(), model)
    with pytest.raises(RuntimeError, match="different drafts"):
        publish_v2.publish_each(
            {"_v2": model}, raw, site, day("2015-07-01"), {"draft-x-y"}, lambda frame: frame
        )
    assert not list((site / "forecasts_v2").iterdir())


class Constant:
    def predict(self, x, rows):
        return np.full(len(rows), 0.5)


@pytest.mark.parametrize("shift", [None, -1.0])
def test_shift_moves_the_forecast_and_older_models_have_none(shift):
    forecaster = Forecaster()
    forecaster.models = {"only": Constant()}
    forecaster.encoder = SimpleNamespace(transform=lambda rows: rows)
    if shift is not None:
        forecaster.shift = shift
    chance, _ = forecaster.predict(pd.DataFrame({"name": ["draft-x-y"]}))
    assert chance[0] == pytest.approx(expit(shift or 0.0))


def test_the_updated_index_is_kept_for_the_next_run(tmp_path, monkeypatch):
    saved = []
    index = SimpleNamespace(save=saved.append, messages=list)
    site = tmp_path / "site"
    (site / "forecasts").mkdir(parents=True)
    (site / "forecasts" / "a.csv").write_text("name\ndraft-x-y\n")
    summary = {"generated": "2015-07-01T00:00:00Z", "latest": "a.csv"}
    (site / "summary.json").write_text(json.dumps(summary))
    monkeypatch.setattr(publish_v2, "MailIndex", SimpleNamespace(load=lambda *_: index))
    for name in ("sender_key", "update", "History", "Reader", "describer", "publish_each"):
        monkeypatch.setattr(publish_v2, name, lambda *_: None)
    argv = ["publish_v2", "--site", str(site), "--index", str(tmp_path / "index")]
    monkeypatch.setattr("sys.argv", argv)
    publish_v2.main()
    assert saved == [tmp_path / "index"]
