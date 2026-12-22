"""One-time test on cutoffs from January 2022 to July 2024.

Models are fitted once, on outcomes known by January 2022, and then left unchanged.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit

from rfc_oracle.backtest import candidates, forecast
from rfc_oracle.baselines import add_rules, interval, score
from rfc_oracle.combine import BASES, RULES, log_odds
from rfc_oracle.models import LIVE

FIT_AS_OF = pd.Timestamp("2022-01-01", tz="UTC")
LAST = pd.Timestamp("2024-07-01", tz="UTC")


def report(results):
    names = [*RULES, *BASES, "average"]
    for group in ["all", *LIVE]:
        part = results if group == "all" else results[results["state"] == group]
        y = part["rfc_24m"].to_numpy()
        print(f"\n{group}: {len(part)} rows, {int(y.sum())} became RFCs ({y.mean():.1%})")
        by_date = [rows for _, rows in part.groupby("cutoff")]
        table = {
            name: pd.DataFrame(
                [score(r["rfc_24m"].to_numpy(), r[name].to_numpy(float)) for r in by_date]
            ).mean()
            for name in names
        }
        print(pd.DataFrame(table).T.round(4).to_string())
        for better, worse in (
            ("average", "rule"),
            ("average", "rule_bands"),
            ("average", "direct"),
            ("path_recent", "final_expiry"),
        ):
            low, high = interval(
                y, part[better].to_numpy(), part[worse].to_numpy(), part["family"], draws=500
            )
            print(f"{better} over {worse}, pooled PR-AUC gain: {low:+.3f} to {high:+.3f}")

    print("\ncalibration of the average, live drafts")
    live = results[results["state"] != "dormant"]
    bands = pd.cut(live["average"], np.linspace(0, 1, 11), include_lowest=True)
    print(
        live.groupby(bands, observed=True)
        .agg(rows=("average", "size"), forecast=("average", "mean"), actual=("rfc_24m", "mean"))
        .round(3)
        .to_string()
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--out", type=Path, default=Path("data/final_test.parquet"))
    args = parser.parse_args()
    if args.out.exists():
        print("The test has already been run; showing the saved forecasts.")
        report(pd.read_parquet(args.out))
        return

    data = add_rules(pd.read_parquet(args.data, filters=[("cutoff", "<=", LAST)]))
    dates = sorted(d for d in data["cutoff"].unique() if d >= FIT_AS_OF)
    results = forecast(data, FIT_AS_OF, candidates(), dates)
    results["average"] = expit(log_odds(results, BASES).mean(axis=1))
    results.to_parquet(args.out, index=False)
    report(results)


if __name__ == "__main__":
    main()
