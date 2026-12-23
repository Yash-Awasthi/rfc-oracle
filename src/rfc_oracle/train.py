"""Fit the frozen design on every outcome known today and save it for the command-line tool."""

import argparse
from pathlib import Path

import joblib
import pandas as pd

from rfc_oracle.backtest import add_mail
from rfc_oracle.download import SNAPSHOT
from rfc_oracle.forecaster import Forecaster
from rfc_oracle.snapshots import STREAM_FEATURES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--out", type=Path, default=Path("models/forecaster.joblib"))
    parser.add_argument("--discussion", type=Path, help="add these mailing list features")
    parser.add_argument("--reader", type=Path, help="add these language model scores")
    parser.add_argument("--streams", action="store_true", help="add the other streams' states")
    parser.add_argument("--climate", action="store_true", help="shift by the recent climate")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists, and a published model is never replaced")

    data, extra = add_mail(pd.read_parquet(args.data), args.discussion, args.reader)
    if args.streams:
        extra = extra + STREAM_FEATURES
    forecaster = Forecaster(extra, args.climate).fit(data, pd.Timestamp(SNAPSHOT))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(forecaster, args.out, compress=3)
    print(f"saved {args.out} ({args.out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
