"""Combine the base forecasts and compare everything over past dates.

At each origin the combiner is fitted only on earlier origins whose outcomes were already known.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit

from rfc_oracle.baselines import interval, score
from rfc_oracle.models import LIVE, known_by
from rfc_oracle.snapshots import HORIZON_MONTHS

BASES = ["direct", "direct_recent", "final_expiry", "path", "path_recent", "neural_path"]
RULES = ["rule", "rule_bands"]


def log_odds(frame, names):
    return logit(np.clip(frame[names].to_numpy(float), 1e-4, 1 - 1e-4))


class Combiner:
    """Weighted average of log-odds, with a shift and slope for each state.

    Weights are non-negative and sum to one. Shifts and slopes are pulled towards no change, so
    with little evidence the result is close to a plain average.
    """

    def __init__(self, names=BASES, penalty=20.0):
        self.names, self.penalty = names, penalty

    def _forecast(self, parameters, odds, state):
        size = len(self.names)
        weights = np.exp(parameters[:size] - parameters[:size].max())
        shift = parameters[size : size + len(LIVE)]
        slope = np.exp(parameters[size + len(LIVE) :])
        return expit(shift[state] + slope[state] * (odds @ (weights / weights.sum())))

    def fit(self, frame):
        odds, y = log_odds(frame, self.names), frame["rfc_24m"].to_numpy(float)
        state = pd.Categorical(frame["state"], categories=LIVE).codes

        def loss(parameters):
            p = np.clip(self._forecast(parameters, odds, state), 1e-6, 1 - 1e-6)
            fit = -(y * np.log(p) + (1 - y) * np.log(1 - p)).sum()
            return fit + self.penalty * (parameters**2).sum()

        start = np.zeros(len(self.names) + 2 * len(LIVE))
        self.parameters = minimize(loss, start, method="L-BFGS-B").x
        return self

    def predict(self, frame):
        state = pd.Categorical(frame["state"], categories=LIVE).codes
        return self._forecast(self.parameters, log_odds(frame, self.names), state)

    def weights(self):
        raw = np.exp(self.parameters[: len(self.names)])
        return dict(zip(self.names, raw / raw.sum(), strict=True))


def combine_over_time(data, first):
    results = []
    for origin in sorted(data["cutoff"].unique()):
        if origin < first:
            continue
        rows = data[data["cutoff"] == origin].copy()
        past = data[known_by(data, origin, HORIZON_MONTHS)]
        rows["average"] = expit(log_odds(rows, BASES).mean(axis=1))
        rows["combined"] = Combiner().fit(past).predict(rows)
        for name in ("direct", "path", "path_recent"):
            rows[f"{name}_cal"] = Combiner([name]).fit(past).predict(rows)
        results.append(rows)
    return pd.concat(results, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/backtest"))
    parser.add_argument("--first", default="2015-01", help="first origin to score")
    args = parser.parse_args()

    data = pd.concat([pd.read_parquet(p) for p in sorted(args.data.glob("*.parquet"))])
    data = data.reset_index(drop=True)
    results = combine_over_time(data, pd.Timestamp(f"{args.first}-01", tz="UTC"))
    names = [*RULES, *BASES, "direct_cal", "path_cal", "path_recent_cal", "average", "combined"]
    print(f"{results['cutoff'].nunique()} origins, {len(results)} forecasts")

    for group in LIVE:
        part = results[results["state"] == group]
        # Scores are averaged over origins so that no date is ranked against another.
        table = pd.DataFrame(
            {
                name: pd.DataFrame(
                    [
                        score(rows["rfc_24m"].to_numpy(), rows[name].to_numpy(float))
                        for _, rows in part.groupby("cutoff")
                    ]
                ).mean()
                for name in names
            }
        ).T
        y = part["rfc_24m"].to_numpy()
        print(f"\n{group}: {len(part)} rows, {int(y.sum())} became RFCs ({y.mean():.1%})")
        print(table.round(4).to_string())
        for better, worse in (
            ("path_recent", "final_expiry"),
            ("path_recent", "direct_recent"),
            ("combined", "direct"),
            ("combined", "rule_bands"),
        ):
            low, high = interval(
                y, part[better].to_numpy(), part[worse].to_numpy(), part["family"], draws=300
            )
            print(f"{better} over {worse}, pooled PR-AUC gain: {low:+.3f} to {high:+.3f}")


if __name__ == "__main__":
    main()
