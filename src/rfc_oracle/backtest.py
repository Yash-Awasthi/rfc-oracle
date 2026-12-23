"""Fit every base model as of past dates and save forecasts for the drafts alive on each date.

Origins stop at the validation cutoff, so the test period is never read here.
"""

import argparse
import time
from pathlib import Path

import pandas as pd

from rfc_oracle.baselines import VALIDATION, add_rules, rate_by
from rfc_oracle.discussion import DISCUSSION_FEATURES
from rfc_oracle.models import DirectModel, Encoder, NeuralPathModel, PathModel, known_by
from rfc_oracle.snapshots import HORIZON_MONTHS, STREAM_FEATURES


def candidates():
    return {
        "direct": DirectModel(),
        "direct_recent": DirectModel(half_life=4),
        "final_expiry": PathModel(half_life=4, final_expiry=True),
        "path": PathModel(),
        "path_recent": PathModel(half_life=4),
        "neural_path": NeuralPathModel(half_life=4),
    }


def forecast(data, origin, models, dates=None, extra=()):
    """Fit on outcomes known at `origin`, then forecast the drafts alive on `dates`."""
    history = data[data["cutoff"] < origin].reset_index(drop=True)
    rows = data[data["cutoff"].isin([origin] if dates is None else dates)].reset_index(drop=True)
    encoder = Encoder(extra=extra).fit(history)
    x_history, x_rows = encoder.transform(history), encoder.transform(rows)

    labelled = history[known_by(history, origin, HORIZON_MONTHS)]
    result = rows[["cutoff", "name", "family", "state", "rfc_24m"]].copy()
    result["rule"] = rate_by(labelled, rows, ["rule"])
    result["rule_bands"] = rate_by(labelled, rows, ["adopted", "revision_band"])
    for name, model in models.items():
        started = time.time()
        result[name] = model.fit(x_history, history, origin).predict(x_rows, rows)
        print(f"{origin:%Y-%m} {name} {time.time() - started:.0f}s", flush=True)
    return result


def add_mail(data, discussion=None, reader=None):
    """Join mailing list features to the snapshots, and name the columns added."""
    extra = []
    if discussion:
        extra += DISCUSSION_FEATURES
        data = data.merge(pd.read_parquet(discussion), on=["name", "cutoff"], validate="one_to_one")
    if reader:
        scores = pd.concat([pd.read_parquet(path) for path in sorted(reader.glob("*.parquet"))])
        extra += [name for name in scores.columns if name.startswith("reader_")]
        # Drafts without discussion have no scores and stay blank.
        data = data.merge(scores, on=["name", "cutoff"], how="left", validate="one_to_one")
    return data, extra


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origins", nargs="+", help="cutoffs such as 2016-01")
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--out", type=Path, default=Path("data/backtest"))
    parser.add_argument("--discussion", type=Path, help="add these mailing list features")
    parser.add_argument("--reader", type=Path, help="add these language model scores")
    parser.add_argument("--streams", action="store_true", help="add the other streams' states")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    data = add_rules(pd.read_parquet(args.data, filters=[("cutoff", "<=", VALIDATION)]))
    data, extra = add_mail(data, args.discussion, args.reader)
    if args.streams:
        extra = extra + STREAM_FEATURES
    for text in args.origins:
        origin = pd.Timestamp(f"{text}-01", tz="UTC")
        if origin > VALIDATION:
            parser.error(f"{text} is after the validation cutoff")
        forecast(data, origin, candidates(), extra=extra).to_parquet(
            args.out / f"{text}.parquet", index=False
        )


if __name__ == "__main__":
    main()
