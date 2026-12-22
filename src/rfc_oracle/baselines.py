"""Score the baselines for P(RFC within 24 months) on the validation cutoff.

The test cutoffs are never read here.
"""

import argparse
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss

from rfc_oracle.snapshots import FEATURES

LABEL = "rfc_24m"
TRAIN_END = pd.Timestamp("2018-01-01", tz="UTC")
VALIDATION = pd.Timestamp("2020-01-01", tz="UTC")
STATES = ["individual", "adopted", "iesg", "dormant"]


def rate_by(train, rows, keys):
    """Smoothed training rate for each combination of keys."""
    overall = train[LABEL].mean()
    stats = train.groupby(keys)[LABEL].agg(["sum", "count"])
    rates = ((stats["sum"] + 5 * overall) / (stats["count"] + 5)).rename("rate").reset_index()
    return rows[keys].merge(rates, on=keys, how="left")["rate"].fillna(overall).to_numpy()


def add_rules(frame):
    return frame.assign(
        rule=frame["adopted"] & (frame["own_revisions"] >= 3),
        revision_band=pd.cut(frame["own_revisions"], [0, 1, 2, 4, 7, 12, 1000], labels=False),
    )


def as_matrix(frame):
    matrix = frame[FEATURES].copy()
    matrix["state"] = pd.Categorical(matrix["state"], categories=STATES)
    return matrix


def fit_gbdt(train):
    model = lgb.LGBMClassifier(
        n_estimators=300,
        learning_rate=0.03,
        num_leaves=31,
        min_child_samples=100,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=0,
        verbose=-1,
    )
    return model.fit(as_matrix(train), train[LABEL])


def predictions(train, rows):
    return {
        "base rate by state": rate_by(train, rows, ["state"]),
        "rule of thumb": rate_by(train, rows, ["rule"]),
        "prefix and revision band": rate_by(train, rows, ["adopted", "revision_band"]),
        "gbdt": fit_gbdt(train).predict_proba(as_matrix(rows))[:, 1],
    }


def score(y, p):
    top = np.argsort(-p, kind="stable")[: max(1, len(p) // 10)]
    return {
        "pr_auc": average_precision_score(y, p),
        "brier": brier_score_loss(y, p),
        "log_loss": log_loss(y, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1]),
        "top_decile": y[top].mean(),
        "mean_p": p.mean(),
    }


def interval(y, better, worse, families, draws=500):
    """95% interval for the PR-AUC gain, resampling whole families."""
    rng = np.random.default_rng(0)
    codes, unique = pd.factorize(families)
    members = [np.flatnonzero(codes == i) for i in range(len(unique))]
    gains = []
    for _ in range(draws):
        rows = np.concatenate([members[i] for i in rng.integers(len(members), size=len(members))])
        if y[rows].any():
            gains.append(
                average_precision_score(y[rows], better[rows])
                - average_precision_score(y[rows], worse[rows])
            )
    return np.percentile(gains, [2.5, 97.5])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    args = parser.parse_args()

    data = pd.read_parquet(args.data, filters=[("cutoff", "<=", VALIDATION)])
    data = add_rules(data[data[LABEL].notna()])
    train = data[data["cutoff"] <= TRAIN_END]
    rows = data[data["cutoff"] == VALIDATION].reset_index(drop=True)
    predicted = predictions(train, rows)
    print(f"train {len(train)} rows, validation {len(rows)} rows")

    for group in ["all", *STATES]:
        mask = np.ones(len(rows), bool) if group == "all" else (rows["state"] == group).to_numpy()
        y = rows.loc[mask, LABEL].to_numpy()
        print(f"\n{group}: {mask.sum()} rows, {int(y.sum())} became RFCs ({y.mean():.1%})")
        table = pd.DataFrame({name: score(y, p[mask]) for name, p in predicted.items()}).T
        print(table.round(3).to_string())
        for name in ("rule of thumb", "prefix and revision band"):
            low, high = interval(
                y, predicted["gbdt"][mask], predicted[name][mask], rows.loc[mask, "family"]
            )
            print(f"gbdt PR-AUC gain over {name}: 95% interval {low:+.3f} to {high:+.3f}")


if __name__ == "__main__":
    main()
