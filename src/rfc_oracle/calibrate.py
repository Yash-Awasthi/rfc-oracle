"""Try the two calibration corrections of docs/08-version-3.md on a saved backtest.

Each adds one number to the log-odds of every forecast made on a date, using only what was known then.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit, logit

from rfc_oracle.combine import BASES, log_odds
from rfc_oracle.compare import change, load, losses
from rfc_oracle.models import LIVE
from rfc_oracle.snapshots import HORIZON_MONTHS

RECENT_MONTHS = 12


def fitting_shift(odds, outcomes):
    """The shift that makes the average forecast equal the share that happened."""
    return brentq(lambda shift: expit(odds + shift).mean() - outcomes.mean(), -10, 10)


def outcomes_so_far(forecasts, when):
    """Fitted on earlier forecasts whose 24 months had ended by `when`."""
    ended = forecasts["cutoff"] + pd.DateOffset(months=HORIZON_MONTHS) <= when
    if not ended.any():
        return 0.0
    return fitting_shift(forecasts.loc[ended, "odds"], forecasts.loc[ended, "rfc_24m"])


def recent_climate(snapshots, when):
    """How the newest full year of publication compares with the years before it."""
    newest = when - pd.DateOffset(months=RECENT_MONTHS)
    known = snapshots[snapshots["cutoff"] <= newest]
    rates = (known["state_2"] == "rfc").groupby(known["cutoff"]).mean()
    return float(logit(rates.iloc[-1]) - logit(rates.iloc[:-1].mean()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backtest", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--first", default="2015-01")
    args = parser.parse_args()

    forecasts = load(args.backtest, pd.Timestamp("2000-01-01", tz="UTC"))
    forecasts["odds"] = log_odds(forecasts, BASES).mean(axis=1)
    snapshots = pd.read_parquet(args.data, columns=["cutoff", "state_2"])
    scored = forecasts[forecasts["cutoff"] >= pd.Timestamp(f"{args.first}-01", tz="UTC")]
    y = scored["rfc_24m"].to_numpy(float)
    plain = losses(y, expit(scored["odds"].to_numpy()))

    corrections = {
        "outcomes so far": lambda when: outcomes_so_far(forecasts, when),
        "recent climate": lambda when: recent_climate(snapshots, when),
    }
    print(
        f"{scored['cutoff'].nunique()} dates, {len(scored)} forecasts, log loss {plain.mean():.4f}"
    )
    for name, correction in corrections.items():
        shifts = {when: correction(when) for when in scored["cutoff"].unique()}
        p = expit((scored["odds"] + scored["cutoff"].map(shifts)).to_numpy())
        print(f"\n{name}: shifts " + " ".join(f"{s:+.2f}" for s in shifts.values()))
        for group in ["all", *LIVE]:
            use = np.ones(len(y), bool) if group == "all" else (scored["state"] == group).to_numpy()
            mean, low, high = change(losses(y, p)[use] - plain[use], scored.loc[use, "family"])
            print(
                f"  {group:10} {losses(y, p)[use].mean():.4f} change {mean:+.4f} "
                f"({low:+.4f} to {high:+.4f}), mean forecast {p[use].mean():.3f}, "
                f"actual {y[use].mean():.3f}"
            )


if __name__ == "__main__":
    main()
