"""Publish version 2 beside version 1: the same drafts and moment, plus mailing list discussion.

Run after `rfc_oracle.publish`. Message text is fetched for scoring and never written to disk.
"""

import argparse
import json
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd

from rfc_oracle.discussion import by_draft, features
from rfc_oracle.mail import WORKERS, connect, fetch_headers, folders
from rfc_oracle.mail_index import MailIndex, patiently, sender_key, update
from rfc_oracle.mail_text import BATCH, fetch_texts, latest
from rfc_oracle.publish import publish
from rfc_oracle.reader import Reader
from rfc_oracle.reader_inputs import compose
from rfc_oracle.snapshots import History

VERSION = "_v2"
MISSING_ALLOWED = 0.02


def fetch_messages(folder, uids):
    """Subject and cleaned text by uid."""
    server = connect()
    try:
        if server.select(f'"{folder}"', readonly=True)[0] != "OK":
            raise RuntimeError(f"cannot open {folder}")
        subjects = {}
        for start in range(0, len(uids), BATCH):
            batch = ",".join(map(str, uids[start : start + BATCH]))
            for row in fetch_headers(server, batch, by_uid=True):
                subjects[row["uid"]] = row["subject"]
        return subjects, fetch_texts(server, uids)
    finally:
        server.logout()


def fetch_all(needed):
    server = connect()
    try:
        available = folders(server)
    finally:
        server.logout()
    subjects, bodies = {}, {}
    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = {
            name: pool.submit(patiently, fetch_messages, available[name], sorted(uids))
            for name, uids in needed.items()
        }
        for name, job in jobs.items():
            found = job.result()
            subjects |= {(name, uid): subject for uid, subject in found[0].items()}
            bodies |= {(name, uid): text for uid, text in found[1].items()}
    return subjects, bodies


def describer(messages, history, reader, now, fetch=fetch_all):
    """A function that adds discussion counts and language model scores to live drafts."""

    def describe(frame):
        reach = [history.reach(name, history.replaced, now) for name in frame["name"]]
        counts = pd.DataFrame([features(messages, names, now) for names in reach]).astype(float)
        recent = [latest(messages, names, now) for names in reach]
        needed = defaultdict(set)
        for found in recent:
            for message in found:
                needed[message[6][0]].add(message[6][1])
        subjects, bodies = fetch(needed)
        wanted = sum(map(len, needed.values()))
        missing = sum((s, u) not in subjects for s, uids in needed.items() for u in uids)
        print(f"{wanted} messages to read, {missing} missing", flush=True)
        if missing > MISSING_ALLOWED * wanted:
            raise RuntimeError(f"{missing} of {wanted} messages could not be read")

        places, texts = [], []
        for i, (state, names, found) in enumerate(zip(frame["state"], reach, recent, strict=True)):
            found = [message for message in found if message[6] in subjects]
            if found:
                places.append(i)
                texts.append(compose(state, found, subjects, bodies, names, now))
        # Drafts without discussion have no scores and stay blank, as in training.
        scores = reader.score(texts).set_axis(places).reindex(range(len(frame)))
        print(f"read the discussion of {len(texts)} of {len(frame)} drafts", flush=True)
        return pd.concat([frame.reset_index(drop=True), counts, scores], axis=1)

    return describe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    env = os.environ.get
    parser.add_argument("--raw", type=Path, default=Path(env("RFC_ORACLE_RAW", "data/raw")))
    parser.add_argument(
        "--model",
        type=Path,
        default=Path(env("RFC_ORACLE_MODEL_V2", "models/forecaster_v2.joblib")),
    )
    parser.add_argument(
        "--reader", type=Path, default=Path(env("RFC_ORACLE_READER_DIR", "models/reader"))
    )
    parser.add_argument(
        "--index", type=Path, default=Path(env("RFC_ORACLE_MAIL_INDEX", "data/mail/index"))
    )
    parser.add_argument("--site", type=Path, default=Path(env("RFC_ORACLE_SITE", "site")))
    args = parser.parse_args()

    first = json.loads((args.site / "summary.json").read_text(encoding="utf-8"))
    now = datetime.fromisoformat(first["generated"])
    if (args.site / f"forecasts{VERSION}" / first["latest"]).exists():
        print("already published")
        return
    index = MailIndex.load(args.index, sender_key())
    update(index)
    messages = by_draft(index.messages())
    describe = describer(messages, History(args.raw), Reader(args.reader), now)
    names = set(pd.read_csv(args.site / "forecasts" / first["latest"])["name"])

    def describe_same(frame):
        if set(frame["name"]) != names:
            raise RuntimeError("version 1 covers different drafts, so the two cannot be compared")
        return describe(frame)

    table = publish(args.raw, args.model, args.site, now, VERSION, describe_same)
    print(table.groupby("state")["forecast"].agg(["size", "mean"]).round(3).to_string())


if __name__ == "__main__":
    main()
