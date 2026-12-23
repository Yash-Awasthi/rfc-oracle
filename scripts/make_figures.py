"""Draw the figures in docs/figures from saved results, and print the numbers in them.

Run with `uv run --with matplotlib python scripts/make_figures.py`.
"""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.metrics import average_precision_score

from rfc_oracle.calibrate import recent_climate
from rfc_oracle.combine import BASES, log_odds
from rfc_oracle.compare import load, losses

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path("docs/figures")
GREY, ORANGE, BLUE = "#999999", "#E69F00", "#0072B2"
STATES = ["individual", "adopted", "iesg", "dormant"]
LABELS = ["Individual", "Working group", "IESG review", "Dormant"]


def save(figure, name):
    figure.tight_layout()
    figure.savefig(OUT / f"{name}.png", dpi=160, facecolor="white")
    plt.close(figure)


def axes(title, ylabel):
    figure, ax = plt.subplots(figsize=(7.5, 4))
    ax.set_title(title, loc="left", fontsize=11)
    ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#dddddd")
    ax.set_axisbelow(True)
    return figure, ax


def test_ranking(test):
    models = [
        ("Rule of thumb", "rule", GREY),
        ("Single classifier", "direct_recent", ORANGE),
        ("Average of six (version 1)", "average", BLUE),
    ]
    figure, ax = axes("Ranking future RFCs, test 2022 to 2024 (higher is better)", "PR-AUC")
    for i, (label, column, colour) in enumerate(models):
        values = []
        for state in STATES:
            rows = test[test["state"] == state]
            by_date = [
                average_precision_score(g["rfc_24m"], g[column].astype(float))
                for _, g in rows.groupby("cutoff")
            ]
            values.append(np.mean(by_date))
        bars = ax.bar(np.arange(4) + (i - 1) * 0.27, values, 0.26, label=label, color=colour)
        ax.bar_label(bars, fmt="%.2f", fontsize=8)
        print("test", column, dict(zip(STATES, np.round(values, 3), strict=True)))
    ax.set_xticks(range(4), LABELS)
    ax.set_ylim(0, 1.05)
    ax.legend(frameon=False, fontsize=9)
    save(figure, "test-ranking")


def test_calibration(test):
    p, y = test["average"].astype(float), test["rfc_24m"].astype(float)
    band = pd.cut(p, [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    table = (
        pd.DataFrame({"p": p, "y": y})
        .groupby(band, observed=True)
        .agg(forecast=("p", "mean"), actual=("y", "mean"), count=("y", "size"))
    )
    figure, ax = axes("Version 1 ran high on the test (dots below the line)", "Share published")
    ax.plot([0, 1], [0, 1], color=GREY, linestyle="--", linewidth=1)
    ax.plot(table["forecast"], table["actual"], marker="o", color=BLUE)
    ax.set_xlabel("Average forecast in the band")
    save(figure, "test-calibration")
    print(table.round(3).to_string(index=False))


def versions():
    first = pd.Timestamp("2015-01-01", tz="UTC")
    snapshots = pd.read_parquet("data/snapshots.parquet", columns=["cutoff", "state_2"])
    figure, ax = axes("Error on past dates, 2015 to 2020 (lower is better)", "Log loss")
    for label, folder, colour, climate in [
        ("Version 1", "backtest_v2", GREY, False),
        ("Version 2: + mailing lists", "backtest_v4", ORANGE, False),
        ("Version 3: + streams and correction", "backtest_v5", BLUE, True),
    ]:
        data = load(Path("data") / folder, first)
        odds = log_odds(data, BASES).mean(axis=1)
        if climate:
            shifts = {c: recent_climate(snapshots, c) for c in data["cutoff"].unique()}
            odds = odds + data["cutoff"].map(shifts).to_numpy()
        loss = pd.Series(losses(data["rfc_24m"].to_numpy(float), expit(odds)))
        by_date = loss.groupby(data["cutoff"]).mean()
        ax.plot(by_date.index, by_date, marker="o", label=label, color=colour)
        print(label, len(loss), round(loss.mean(), 4))
    ax.legend(frameon=False, fontsize=9)
    save(figure, "versions")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    test = pd.read_parquet("data/final_test.parquet")
    test_ranking(test)
    test_calibration(test)
    versions()


if __name__ == "__main__":
    main()
