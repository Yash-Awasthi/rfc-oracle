"""Measure how often expired draft lineages return, and how often they become RFCs."""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from rfc_oracle.download import SNAPSHOT, read_table

LIFETIME = timedelta(days=185)
FOLLOW_UP = timedelta(days=730)


def doc_name(uri):
    return uri.rstrip("/").rsplit("/", 1)[-1]


def parse_time(text):
    return datetime.fromisoformat(text)


def lineage_finder(links):
    parent = {}

    def find(name):
        parent.setdefault(name, name)
        while parent[name] != name:
            parent[name] = parent[parent[name]]
            name = parent[name]
        return name

    for a, b in links:
        parent[find(a)] = find(b)
    return find


def dormant_spells(revisions, published=None, iesg=None):
    """Return (start, return time or None) pairs for one lineage; revisions must be sorted.

    Uses revision gaps because recorded expiry events are missing or biased in many years.
    Drafts do not lapse during IESG review, so gaps starting there are ignored.
    """
    spells = []
    for i, last in enumerate(revisions):
        start = last + LIFETIME
        back = revisions[i + 1] if i + 1 < len(revisions) else None
        if published and (back is None or back > published):
            back = published
        if back is not None and back <= start:
            continue
        if iesg and start >= iesg:
            break
        spells.append((start, back))
    return spells


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    raw = parser.parse_args().raw

    drafts = {row["name"] for row in read_table(raw, "drafts")}
    replaces = [(doc_name(r["source"]), doc_name(r["target"])) for r in read_table(raw, "replaces")]
    find = lineage_finder([(a, b) for a, b in replaces if a in drafts and b in drafts])

    first_seen = {}
    for row in read_table(raw, "new_revision"):
        key, when = (doc_name(row["doc"]), row["rev"]), parse_time(row["time"])
        if key[0] in drafts:
            first_seen[key] = min(when, first_seen.get(key, when))
    revisions = defaultdict(list)
    for (name, _), when in first_seen.items():
        revisions[find(name)].append(when)

    iesg = {}
    for table in ("iesg_started", "iesg_approved"):
        for row in read_table(raw, table):
            name, when = doc_name(row["doc"]), parse_time(row["time"])
            if name in drafts:
                iesg[find(name)] = min(when, iesg.get(find(name), when))

    rfc_time = {doc_name(r["doc"]): parse_time(r["time"]) for r in read_table(raw, "published_rfc")}
    published = {}
    for row in read_table(raw, "became_rfc"):
        name, when = doc_name(row["source"]), rfc_time.get(doc_name(row["target"]))
        if when and name in drafts:
            key = find(name)
            published[key] = min(when, published.get(key, when))

    end = parse_time(SNAPSHOT)
    spells = {
        key: [
            spell
            for spell in dormant_spells(sorted(times), published.get(key), iesg.get(key))
            if spell[0] < end
        ]
        for key, times in revisions.items()
    }

    with_rfc = [key for key in spells if key in published]
    print(f"lineages {len(spells)}, became RFC {len(with_rfc)}")
    for days in (0, 30, 90, 180):
        count = sum(
            any(back - start >= timedelta(days=days) for start, back in spells[key])
            for key in with_rfc
        )
        print(f"RFC lineages dormant {days}+ days first: {count} ({count / len(with_rfc):.1%})")

    by_year = defaultdict(lambda: [0, 0, 0])
    for key, items in spells.items():
        for start, back in items:
            if start + FOLLOW_UP > end:
                continue
            row = by_year[start.year]
            row[0] += 1
            row[1] += back is not None and back - start <= FOLLOW_UP
            row[2] += key in published and published[key] - start <= FOLLOW_UP
    print("year  dormant  back in 24m  RFC in 24m")
    for year, (n, back, rfc) in sorted(by_year.items()):
        print(f"{year}  {n:7d}  {back / n:11.1%}  {rfc / n:10.1%}")
    n, back, rfc = map(sum, zip(*by_year.values()))
    print(f"all   {n:7d}  {back / n:11.1%}  {rfc / n:10.1%}")


if __name__ == "__main__":
    main()
