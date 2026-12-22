"""Compare two backtests of the six-model average, forecast by forecast."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.metrics import average_precision_score

from rfc_oracle.combine import BASES, log_odds
from rfc_oracle.models import LIVE


def load(folder, first):
    data = pd.concat([pd.read_parquet(path) for path in sorted(folder.glob("*.parquet"))])
    data = data[data["cutoff"] >= first]
    return data.sort_values(["cutoff", "name"]).reset_index(drop=True)


def losses(y, p):
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def change(difference, families, draws=1000):
    """Mean difference and its 95% interval, resampling whole families."""
    codes, unique = pd.factorize(families)
    totals = np.bincount(codes, weights=difference, minlength=len(unique))
    sizes = np.bincount(codes, minlength=len(unique))
    rng = np.random.default_rng(0)
    means = []
    for _ in range(draws):
        pick = rng.integers(len(unique), size=len(unique))
        means.append(totals[pick].sum() / sizes[pick].sum())
    return difference.mean(), *np.percentile(means, [2.5, 97.5])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--first", default="2015-01")
    args = parser.parse_args()

    first = pd.Timestamp(f"{args.first}-01", tz="UTC")
    old, new = load(args.old, first), load(args.new, first)
    if not old[["cutoff", "name", "rfc_24m"]].equals(new[["cutoff", "name", "rfc_24m"]]):
        parser.error("the two backtests do not cover the same forecasts")
    y = old["rfc_24m"].to_numpy(float)
    p = {key: expit(log_odds(d, BASES).mean(axis=1)) for key, d in (("old", old), ("new", new))}
    difference = losses(y, p["new"]) - losses(y, p["old"])

    rows = {}
    for group in ["all", *LIVE]:
        use = np.ones(len(old), bool) if group == "all" else (old["state"] == group).to_numpy()
        mean, low, high = change(difference[use], old.loc[use, "family"])
        dates = [np.flatnonzero(use & (old["cutoff"] == c)) for c in old["cutoff"].unique()]
        rows[group] = {
            "loss_old": losses(y, p["old"])[use].mean(),
            "loss_new": losses(y, p["new"])[use].mean(),
            "change": mean,
            "low": low,
            "high": high,
            **{
                f"pr_auc_{key}": np.mean([average_precision_score(y[i], p[key][i]) for i in dates])
                for key in p
            },
        }
    print(f"{old['cutoff'].nunique()} dates, {len(old)} forecasts")
    print(pd.DataFrame(rows).T.round(4).to_string())


if __name__ == "__main__":
    main()
