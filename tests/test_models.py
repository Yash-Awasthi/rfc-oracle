import numpy as np
import pandas as pd
import pytest

from rfc_oracle.combine import BASES, Combiner
from rfc_oracle.models import (
    DORMANT,
    LIVE,
    NUMERIC,
    RFC,
    DirectModel,
    Encoder,
    NeuralPathModel,
    PathModel,
    known_by,
    state_paths,
)

AS_OF = pd.Timestamp("2016-01-01", tz="UTC")


@pytest.fixture(scope="module")
def frame():
    """Random paths in which a higher `revisions` value makes publication more likely."""
    rng = np.random.default_rng(0)
    rows = []
    for i in range(3000):
        cutoff = pd.Timestamp(f"{rng.integers(2010, 2016)}-01-01", tz="UTC")
        strength = rng.random()
        path = [LIVE[rng.integers(4)]]
        for _ in range(4):
            if path[-1] == "rfc" or rng.random() < 0.4 * strength:
                path.append("rfc")
            else:
                path.append(LIVE[rng.integers(4)])
        row = dict.fromkeys(NUMERIC, 0.0) | {"revisions": strength, "silence_days": np.nan}
        row |= {"cutoff": cutoff, "name": f"draft-{i}", "text": "", "state": path[0]}
        row |= {f"state_{k}": path[k] for k in range(1, 5)}
        rows.append(row | {"rfc_24m": float(path[4] == "rfc")})
    return pd.DataFrame(rows)


def test_known_by_excludes_unobserved_outcomes(frame):
    allowed = frame[known_by(frame, AS_OF, 24)]
    assert allowed["cutoff"].max() == pd.Timestamp("2014-01-01", tz="UTC")


@pytest.mark.parametrize(
    "model",
    [
        DirectModel(),
        PathModel(half_life=4),
        PathModel(final_expiry=True),
        NeuralPathModel(epochs=40, seeds=1),
    ],
    ids=["direct", "path", "final_expiry", "neural"],
)
def test_models_learn_and_ignore_future_outcomes(frame, model):
    x = Encoder(text_size=0).fit(frame).transform(frame)
    p = model.fit(x, frame, AS_OF).predict(x, frame)
    assert ((p >= 0) & (p <= 1)).all()
    live = (frame["state"] != "dormant").to_numpy()
    high = (frame["revisions"] > 0.5).to_numpy()
    assert p[live & high].mean() > p[live & ~high].mean() + 0.1

    changed = frame.copy()
    late = changed["cutoff"] + pd.DateOffset(months=24) > AS_OF
    changed.loc[late, "rfc_24m"] = 1 - changed.loc[late, "rfc_24m"]
    changed.loc[late, "state_4"] = "rfc"
    np.testing.assert_allclose(model.fit(x, changed, AS_OF).predict(x, changed), p, rtol=1e-5)


def test_final_expiry_paths_never_leave_dormant():
    frame = pd.DataFrame(
        [["individual", "dormant", "adopted", "rfc", "rfc"]],
        columns=["state", "state_1", "state_2", "state_3", "state_4"],
    )
    assert state_paths(frame)[0, 3] == RFC
    assert (state_paths(frame, final_expiry=True)[0, 1:] == DORMANT).all()


def test_combiner_prefers_the_informative_model():
    rng = np.random.default_rng(0)
    p = rng.uniform(0.05, 0.95, 4000)
    frame = pd.DataFrame({name: rng.uniform(0.05, 0.95, 4000) for name in BASES})
    frame["path"] = p
    frame["state"] = "adopted"
    frame["rfc_24m"] = (rng.random(4000) < p).astype(float)
    weights = Combiner(penalty=1.0).fit(frame).weights()
    assert max(weights, key=weights.get) == "path"
    assert sum(weights.values()) == pytest.approx(1)
