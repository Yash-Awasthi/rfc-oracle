import numpy as np
import pandas as pd
import pytest
from scipy.special import expit, logit

from rfc_oracle.calibrate import fitting_shift, outcomes_so_far, recent_climate


def when(text):
    return pd.Timestamp(text, tz="UTC")


def test_shift_matches_the_share_that_happened():
    odds, outcomes = np.array([-1.0, 0.0, 1.0]), np.array([0.0, 0.0, 1.0])
    assert expit(odds + fitting_shift(odds, outcomes)).mean() == pytest.approx(1 / 3)


def test_only_forecasts_whose_24_months_ended_are_used():
    forecasts = pd.DataFrame(
        {
            "cutoff": [when("2013-01-01")] * 2 + [when("2014-07-01")] * 2,
            "odds": [0.0] * 4,
            "rfc_24m": [1.0, 0.0, 1.0, 1.0],
        }
    )
    assert outcomes_so_far(forecasts, when("2014-07-01")) == 0.0
    assert outcomes_so_far(forecasts, when("2015-01-01")) == pytest.approx(0.0, abs=1e-9)
    assert outcomes_so_far(forecasts.iloc[[0, 1, 2]], when("2016-07-01")) > 0


def test_recent_climate_ignores_groups_without_a_full_year():
    states = {"2013-01-01": ["rfc", "adopted"], "2013-07-01": ["rfc", "x", "x", "x"]}
    states["2014-07-01"] = ["rfc"] * 3
    rows = [(when(c), s) for c, group in states.items() for s in group]
    snapshots = pd.DataFrame(rows, columns=["cutoff", "state_2"])
    assert recent_climate(snapshots, when("2014-07-01")) == pytest.approx(logit(0.25) - logit(0.5))
