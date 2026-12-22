"""Count mailing list discussion of each draft, as visible at each cutoff."""

import argparse
import gzip
import json
import os
import re
from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import chain
from pathlib import Path

import pandas as pd

from rfc_oracle.snapshots import History

DRAFT = re.compile(r"draft-[a-z0-9]+(?:-[a-z0-9]+)+")
AUTOMATIC = re.compile(
    r"^(\[[^]]*\]\s*)*(i-d[ -]action|new version not|protocol action|document action|last call:"
    r"|rfc \d+ on|.*state (update|change)|.*datatracker)"
)
TOPICS = {
    "last_call": re.compile(r"wglc|last[ -]call"),
    "adoption": re.compile(r"adopt"),
    "review": re.compile(r"\breview\b|secdir|genart|gen-art|opsdir|artart|tsvart|rtgdir"),
}
DISCUSSION_FEATURES = [
    "mail_total",
    "mail_180d",
    "mail_365d",
    "mail_days_since",
    "mail_people",
    "mail_people_365d",
    "mail_replies_365d",
    "mail_threads_365d",
    "mail_last_call",
    "mail_last_call_days",
    "mail_adoption",
    "mail_adoption_days",
    "mail_review",
    "mail_review_days",
]


def visible_at(date, received):
    """When a message could first be read; None if its dates are unusable."""
    try:
        sent = datetime.fromisoformat(date)
        arrived = datetime.strptime(received.strip(), "%d-%b-%Y %H:%M:%S %z")
        sent = (sent if sent.tzinfo else sent.replace(tzinfo=UTC)).astimezone(UTC)
        arrived = arrived.astimezone(UTC)
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None
    # A long delay means the archive was imported later, not that the message was late.
    if arrived - sent > timedelta(days=30):
        return sent
    return max(sent, arrived)


def link(rows, source, threads):
    """Yield (drafts, time, sender, message id, thread, is reply, topics, source) in archive order.

    Covers every message about a draft. The time is None for those that are not counted, which only
    carry the thread on. `threads` is updated, so a list can be continued later.
    """
    for row in rows:
        subject = row["subject"].lower()
        names = {re.sub(r"-\d\d$", "", name) for name in DRAFT.findall(subject)}
        parent = threads.get(row["parent"])
        root = parent[0] if parent else row["id"]
        names = names or (parent[1] if parent else set())
        if not names:
            continue
        threads[row["id"]] = (root, names)
        when = None if AUTOMATIC.search(subject) else visible_at(row["date"], row["received"])
        topics = tuple(bool(pattern.search(subject)) for pattern in TOPICS.values())
        yield (
            names,
            when,
            row["sender"],
            row["id"],
            root,
            bool(parent),
            topics,
            (source, row["uid"]),
        )


def read_headers(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        yield from map(json.loads, handle)


def linked_messages(path):
    return list(link(read_headers(path), path.name.removesuffix(".jsonl.gz"), {}))


def by_draft(linked):
    """Counted messages by draft in time order, taking a cross-posted message once."""
    drafts = defaultdict(dict)
    for names, *message in linked:
        if message[0] is None:
            continue
        for name in names:
            kept = drafts[name].get(message[2])
            if kept is None or message[0] < kept[0]:
                drafts[name][message[2]] = message
    return {
        name: sorted(messages.values(), key=lambda m: (m[0], m[2]))
        for name, messages in drafts.items()
    }


def load_messages(folder):
    with ProcessPoolExecutor(6) as pool:
        found = pool.map(linked_messages, sorted(folder.glob("*.jsonl.gz")), chunksize=8)
        return by_draft(chain.from_iterable(found))


def features(messages, names, when):
    """Discussion of a draft and the drafts it replaced, up to `when`."""
    seen = {}
    for name in names:
        known = messages.get(name, [])
        for message in known[: bisect_right(known, when, key=lambda m: m[0])]:
            seen[message[2]] = message
    result = dict.fromkeys(DISCUSSION_FEATURES)
    year = [m for m in seen.values() if m[0] > when - timedelta(days=365)]
    result |= {
        "mail_total": len(seen),
        "mail_180d": sum(m[0] > when - timedelta(days=180) for m in year),
        "mail_365d": len(year),
        "mail_people": len({m[1] for m in seen.values()}),
        "mail_people_365d": len({m[1] for m in year}),
        "mail_replies_365d": sum(m[4] for m in year),
        "mail_threads_365d": len({m[3] for m in year}),
    }
    if seen:
        result["mail_days_since"] = (when - max(m[0] for m in seen.values())).days
    for i, topic in enumerate(TOPICS):
        times = [m[0] for m in seen.values() if m[5][i]]
        result[f"mail_{topic}"] = len(times)
        if times:
            result[f"mail_{topic}_days"] = (when - max(times)).days
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(os.environ.get("RFC_ORACLE_MAIL", "data/mail/headers"))
    parser.add_argument("--mail", type=Path, default=default)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--out", type=Path, default=Path("data/discussion.parquet"))
    args = parser.parse_args()

    messages = load_messages(args.mail)
    history = History(args.raw)
    rows = pd.read_parquet(args.data, columns=["name", "cutoff"])
    table = pd.DataFrame(
        [
            features(messages, history.reach(name, history.replaced, when), when)
            for name, when in zip(rows["name"], rows["cutoff"].dt.to_pydatetime(), strict=True)
        ]
    ).astype(float)
    pd.concat([rows, table], axis=1).to_parquet(args.out, index=False)
    print(f"{sum(map(len, messages.values()))} linked messages about {len(messages)} names")
    print(f"{(table['mail_total'] > 0).mean():.1%} of {len(rows)} rows have discussion")


if __name__ == "__main__":
    main()
