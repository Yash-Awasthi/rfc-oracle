"""Build one row per live draft per six-month cutoff, using only what was known at the cutoff."""

import argparse
import itertools
import re
from bisect import bisect_right
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from rfc_oracle.download import SNAPSHOT, read_table
from rfc_oracle.revivals import LIFETIME, doc_name, parse_time

HORIZON_MONTHS = 24
STEP_MONTHS = 6
PATH_STEPS = 10
# Drafts untouched for longer than this are left out; almost none return.
MAX_SILENCE = timedelta(days=730)
# Stored first versions are complete from this date. Before it they survive mostly for drafts that
# failed, so their mere presence would reveal the outcome.
FIRST_VERSIONS_FROM = datetime(2012, 4, 1, tzinfo=UTC)

IESG_STAGE = {
    "Publication Requested": 1,
    "Expert Review": 1,
    "AD Evaluation": 2,
    "Last Call Requested": 3,
    "In Last Call": 3,
    "Waiting for Writeup": 4,
    "Waiting for AD Go-Ahead": 4,
    "IESG Evaluation": 5,
    "IESG Evaluation - Defer": 5,
    "Approved-announcement to be sent": 6,
    "Approved-announcement sent": 7,
    "RFC Ed Queue": 7,
}
# Recorded in useful numbers only from about 2013.
WG_STAGE = {
    "Candidate for WG Adoption": 1,
    "Call For Adoption By WG Issued": 2,
    "Adopted by a WG": 3,
    "WG Document": 4,
    "In WG Last Call": 5,
    "Waiting for WG Chair Go-Ahead": 6,
    "WG Consensus: Waiting for Write-Up": 7,
    "Submitted to IESG for Publication": 8,
    "Adopted for WG Info Only": -1,
    "Parked WG Document": -1,
    "Held by WG": -1,
    "Waiting for Implementation": -1,
    "Dead WG Document": -2,
}
# The other publication streams, recorded from 2013. Stages are comparable only within one stream.
STREAMS = {"draft-stream-ise": 1, "draft-stream-irtf": 2, "draft-stream-iab": 3}
STREAM_STAGE = {
    1: {
        "Submission Received": 1,
        "Finding Reviewers": 2,
        "In ISE Review": 3,
        "Response to Review Needed": 3,
        "In IESG Review": 4,
        "Sent to the RFC Editor": 5,
        "No Longer In Independent Submission Stream": -1,
    },
    2: {
        "Candidate RG Document": 1,
        "Active RG Document": 2,
        "In RG Last Call": 3,
        "Waiting for Document Shepherd": 3,
        "Waiting for IRTF Chair": 3,
        "Awaiting IRSG Reviews": 4,
        "IRSG Review": 4,
        "In IRSG Poll": 4,
        "In IESG Review": 5,
        "Sent to the RFC Editor": 6,
        "Parked RG Document": -1,
        "Dead IRTF Document": -2,
    },
    3: {
        "Candidate IAB Document": 1,
        "Active IAB Document": 2,
        "IAB Review": 3,
        "Community Review": 3,
        "Approved by IAB, To Be Sent to RFC Editor": 4,
        "Sent to the RFC Editor": 5,
        "Dead IAB Document": -2,
    },
}
STREAM_FEATURES = ["stream_kind", "stream_stage", "days_in_stream_stage"]
STATE_RANK = {"dormant": 0, "individual": 1, "adopted": 2, "iesg": 3, "rfc": 4}
FEATURES = [
    "state",
    "adopted",
    "revisions",
    "revisions_1y",
    "own_revisions",
    "age_days",
    "silence_days",
    "median_gap_days",
    "last_gap_days",
    "past_lapses",
    "ancestors",
    "days_since_adoption",
    "iesg_stage",
    "days_in_iesg_stage",
    "past_iesg_events",
    "wg_stage",
    "wg_stage_max",
    "days_in_wg_stage",
    "wg_stage_events",
    "wg_submissions_2y",
    "authors",
    "author_drafts_max",
    "author_rfcs_max",
    "author_rfcs_mean",
    "author_success_max",
    "author_drafts_1y",
    "wg_known",
    "wg_age_days",
    "wg_drafts_3y",
    "wg_rfcs_3y",
    "wg_revisions_1y",
    "wg_success",
    "pages",
    "title_words",
    "abstract_words",
    "month",
]


def add_months(when, months):
    total = when.year * 12 + when.month - 1 + months
    return when.replace(year=total // 12, month=total % 12 + 1)


def is_adopted(name):
    return name.startswith(("draft-ietf-", "draft-irtf-"))


def count_between(times, start, end):
    """How many sorted times fall in (start, end]."""
    return bisect_right(times, end) - bisect_right(times, start)


def stage_name(description):
    """New state named in a state change event, without its substate."""
    match = re.search(r"<b>(.*?)</b>", description or "")
    return match.group(1).split("::")[0].strip() if match else ""


class History:
    """Event history of every draft. With `until`, later events are discarded on load.

    `extra` maps table names to further rows, such as events newer than the download.
    """

    def __init__(self, raw, until=None, extra=None):
        def read(table):
            rows = {row["id"]: row for row in (extra or {}).get(table, ())}
            return [r for r in read_table(raw, table) if r["id"] not in rows] + list(rows.values())

        def known(when):
            return until is None or when <= until

        first_seen = {}
        for row in read("new_revision"):
            key, when = (doc_name(row["doc"]), row["rev"]), parse_time(row["time"])
            if key[0].startswith("draft-") and known(when):
                first_seen[key] = min(when, first_seen.get(key, when))
        self.revisions = defaultdict(list)
        for (name, _), when in first_seen.items():
            self.revisions[name].append(when)
        for times in self.revisions.values():
            times.sort()

        # Stage 0 means not under active IESG review.
        self.iesg, self.wg_stages = defaultdict(list), defaultdict(list)
        self.streams = defaultdict(list)
        for row in read("changed_state"):
            name, when = doc_name(row["doc"]), parse_time(row["time"])
            kind, stage = row["state_type"] or "", stage_name(row["desc"])
            if not known(when):
                continue
            if kind.endswith("/draft-iesg/"):
                self.iesg[name].append((when, row["id"], IESG_STAGE.get(stage, 0)))
            elif kind.endswith("/draft-stream-ietf/") and stage in WG_STAGE:
                self.wg_stages[name].append((when, row["id"], WG_STAGE[stage]))
            else:
                stream = STREAMS.get(kind.rstrip("/").rsplit("/", 1)[-1])
                if stream and stage in STREAM_STAGE[stream]:
                    event = (when, row["id"], stream, STREAM_STAGE[stream][stage])
                    self.streams[name].append(event)
        for index in (self.iesg, self.wg_stages, self.streams):
            for events in index.values():
                events.sort()

        rfc_time = {doc_name(r["doc"]): parse_time(r["time"]) for r in read("published_rfc")}
        self.published = {}
        for row in read("became_rfc"):
            name, when = doc_name(row["source"]), rfc_time.get(doc_name(row["target"]))
            if when and known(when):
                self.published[name] = min(when, self.published.get(name, when))

        # Links carry no date, so each is taken as known once both drafts exist.
        self.replaced_by, self.replaced = defaultdict(list), defaultdict(list)
        for row in read("replaces"):
            new, old = doc_name(row["source"]), doc_name(row["target"])
            if new != old and new in self.revisions and old in self.revisions:
                when = max(self.revisions[new][0], self.revisions[old][0])
                self.replaced_by[old].append((when, new))
                self.replaced[new].append((when, old))

        self._load_first_versions(read)
        self._index_groups()
        self._described = {}

    def _load_first_versions(self, read):
        versions, names = {}, {}
        for row in read("first_version"):
            names[f"/{row['id']}/"] = row["name"]
            key = (row["time"], row["id"])
            times = self.revisions.get(row["name"])
            if not times or times[0] < FIRST_VERSIONS_FROM:
                continue
            if row["name"] not in versions or key < versions[row["name"]][0]:
                versions[row["name"]] = (key, row)
        self.first_version = {name: row for name, (_, row) in versions.items()}

        chosen = {f"/{row['id']}/" for row in self.first_version.values()}
        self.authors = defaultdict(set)
        for row in read("first_authors"):
            key = "/" + row["document"].rstrip("/").rsplit("/", 1)[-1] + "/"
            if key in chosen:
                self.authors[names[key]].add(row["person"])
        # Older drafts fall back to today's author list, used for track records only.
        for row in read("authors"):
            name = doc_name(row["document"])
            if name in self.revisions and self.revisions[name][0] < FIRST_VERSIONS_FROM:
                self.authors[name].add(row["person"])
        self.author_drafts, self.author_rfcs = defaultdict(list), defaultdict(list)
        for name, people in self.authors.items():
            for person in people:
                self.author_drafts[person].append(self.revisions[name][0])
                if name in self.published:
                    self.author_rfcs[person].append(self.published[name])
        for index in (self.author_drafts, self.author_rfcs):
            for times in index.values():
                times.sort()

    def _index_groups(self):
        self.wg_drafts, self.wg_rfcs = defaultdict(list), defaultdict(list)
        self.wg_revisions, self.wg_submissions = defaultdict(list), defaultdict(list)
        for name, times in self.revisions.items():
            if is_adopted(name):
                group = name.split("-")[2]
                self.wg_drafts[group].append(times[0])
                self.wg_revisions[group].extend(times)
                started = [event[0] for event in self.iesg.get(name, ()) if event[2]]
                self.wg_submissions[group].extend(started[:1])
                if name in self.published:
                    self.wg_rfcs[group].append(self.published[name])
        for index in (self.wg_drafts, self.wg_rfcs, self.wg_revisions, self.wg_submissions):
            for times in index.values():
                times.sort()

    def context(self, name, when):
        """Author, working group and first-version features at `when`."""
        year, three_years = when - timedelta(days=365), when - timedelta(days=1096)
        people = self.authors.get(name, ())
        drafts = [bisect_right(self.author_drafts[p], when) for p in people]
        rfcs = [bisect_right(self.author_rfcs.get(p, ()), when) for p in people]
        # In draft-smith-quic-topic the third part usually names the intended working group.
        parts = name.split("-")
        group = parts[2] if len(parts) > 2 else ""
        started = self.wg_drafts.get(group, ())
        known = bool(started) and started[0] <= when
        wg_total = bisect_right(started, when)
        wg_rfcs = self.wg_rfcs.get(group, ())
        first = self.first_version.get(name)
        stages = [event for event in self.wg_stages.get(name, ()) if event[0] <= when]
        moves = [event for event in self.streams.get(name, ()) if event[0] <= when]
        return {
            "stream_kind": moves[-1][2] if moves else None,
            "stream_stage": moves[-1][3] if moves else None,
            "days_in_stream_stage": (when - moves[-1][0]).days if moves else None,
            "wg_stage": stages[-1][2] if stages else None,
            "wg_stage_max": max((event[2] for event in stages), default=None),
            "days_in_wg_stage": (when - stages[-1][0]).days if stages else None,
            "wg_stage_events": len(stages),
            "wg_submissions_2y": count_between(
                self.wg_submissions.get(group, ()), when - timedelta(days=730), when
            )
            if known
            else None,
            "authors": len(people) if first and people else None,
            "author_drafts_max": max(drafts, default=None),
            "author_rfcs_max": max(rfcs, default=None),
            "author_rfcs_mean": sum(rfcs) / len(rfcs) if rfcs else None,
            "author_success_max": max(
                (r / (d + 2) for r, d in zip(rfcs, drafts, strict=True)), default=None
            ),
            "author_drafts_1y": max(
                (count_between(self.author_drafts[p], year, when) for p in people), default=None
            ),
            "wg_known": known,
            "wg_age_days": (when - started[0]).days if known else None,
            "wg_drafts_3y": count_between(started, three_years, when) if known else None,
            "wg_rfcs_3y": count_between(wg_rfcs, three_years, when) if known else None,
            "wg_revisions_1y": count_between(self.wg_revisions[group], year, when)
            if known
            else None,
            "wg_success": bisect_right(wg_rfcs, when) / (wg_total + 2) if known else None,
            "pages": first["pages"] if first else None,
            "title_words": len((first["title"] or "").split()) if first else None,
            "abstract_words": len((first["abstract"] or "").split()) if first else None,
            "month": when.month,
        }

    def reach(self, name, links, when):
        """Drafts connected to `name` through links known at `when`, including itself."""
        found, queue = {name}, [name]
        while queue:
            for known_from, other in links.get(queue.pop(), ()):
                if known_from <= when and other not in found:
                    found.add(other)
                    queue.append(other)
        return found

    def is_head(self, name, when):
        return self.revisions[name][0] <= when and not any(
            known_from <= when for known_from, _ in self.replaced_by.get(name, ())
        )

    def describe(self, name, when):
        """State and features of a draft at `when`."""
        family = self.reach(name, self.replaced, when)
        times = sorted(t for member in family for t in self.revisions[member] if t <= when)
        own = bisect_right(self.revisions[name], when)
        gaps = [(b - a).days for a, b in itertools.pairwise(times)]
        events = self.iesg.get(name, ())
        events = events[: bisect_right(events, when, key=lambda event: event[0])]
        stage = events[-1][2] if events else 0
        silence = when - times[-1]
        adopted = is_adopted(name)
        if stage:
            state = "iesg"
        elif silence > LIFETIME:
            state = "dormant"
        else:
            state = "adopted" if adopted else "individual"
        return {
            "state": state,
            "adopted": adopted,
            "revisions": len(times),
            "revisions_1y": len(times) - bisect_right(times, when - timedelta(days=365)),
            "own_revisions": own,
            "age_days": (when - times[0]).days,
            "silence_days": silence.days,
            "median_gap_days": sorted(gaps)[len(gaps) // 2] if gaps else None,
            "last_gap_days": gaps[-1] if gaps else None,
            "past_lapses": sum(gap > LIFETIME.days for gap in gaps),
            "ancestors": len(family) - 1,
            "days_since_adoption": (when - self.revisions[name][0]).days if adopted else None,
            "iesg_stage": stage,
            "days_in_iesg_stage": (when - events[-1][0]).days if stage else None,
            "past_iesg_events": len(events),
        }

    def rows_at(self, when):
        """Features for every unpublished, unreplaced, recently active draft."""
        rows = {}
        for name in self.revisions:
            if not self.is_head(name, when):
                continue
            if name in self.published and self.published[name] <= when:
                continue
            row = self.describe(name, when)
            if row["state"] != "dormant" or row["silence_days"] <= MAX_SILENCE.days:
                rows[name] = row | self.context(name, when)
        return rows

    def state_at(self, name, when):
        key = (name, when)
        if key not in self._described:
            self._described[key] = self.describe(name, when)["state"]
        return self._described[key]

    def rfc_after(self, name, when, end):
        """When the draft or a successor becomes an RFC in (when, end], or None."""
        times = [self.published.get(m) for m in self.reach(name, self.replaced_by, end)]
        return min((t for t in times if t and when < t <= end), default=None)

    def state_after(self, name, when, end):
        """Most advanced state reached at `end` by the draft or its successors."""
        if self.rfc_after(name, when, end):
            return "rfc"
        heads = [m for m in self.reach(name, self.replaced_by, end) if self.is_head(m, end)]
        states = [self.state_at(m, end) for m in heads]
        # Drafts that replace each other leave no head; fall back to the draft itself.
        states = states or [self.state_at(name, end)]
        return max(states, key=STATE_RANK.get)


def cutoffs(first=2004, last=2026):
    return [datetime(y, m, 1, tzinfo=UTC) for y in range(first, last + 1) for m in (1, 7)]


def build(history, end):
    families, records = {}, []
    both = {
        key: history.replaced_by.get(key, []) + history.replaced.get(key, [])
        for key in {*history.replaced_by, *history.replaced}
    }
    for when in cutoffs():
        horizon = add_months(when, HORIZON_MONTHS)
        steps = [add_months(when, STEP_MONTHS * k) for k in range(1, PATH_STEPS + 1)]
        if when > end:
            break
        for name, row in history.rows_at(when).items():
            if name not in families:
                families[name] = min(history.reach(name, both, end))
            rfc = history.rfc_after(name, when, end)
            first = history.first_version.get(name)
            row |= {
                "cutoff": when,
                "name": name,
                "family": families[name],
                "text": f"{first['title']} {first['abstract']}" if first else "",
                "rfc_24m": float(rfc is not None and rfc <= horizon) if horizon <= end else None,
                "rfc_time": rfc,
            }
            for k, step in enumerate(steps, 1):
                row[f"state_{k}"] = history.state_after(name, when, step) if step <= end else None
            records.append(row)
    return pd.DataFrame(records)


def check_leakage(raw, history, when):
    """Rebuild a cutoff with all later events deleted; features must not change."""
    full, cut = history.rows_at(when), History(raw, until=when).rows_at(when)
    if full != cut:
        changed = [n for n in full.keys() | cut.keys() if full.get(n) != cut.get(n)]
        raise AssertionError(
            f"{when:%Y-%m}: {len(changed)} rows use later data, e.g. {changed[:3]}"
        )
    return len(full)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--check", nargs="*", default=["2008-01", "2016-07", "2022-01"])
    args = parser.parse_args()

    history = History(args.raw)
    table = build(history, parse_time(SNAPSHOT))
    table.to_parquet(args.out, index=False)
    print(
        f"{len(table)} rows, {table['name'].nunique()} drafts, {table['cutoff'].nunique()} cutoffs"
    )
    print(pd.crosstab(table["state"], table["state_1"]))
    print(table.groupby("state")["rfc_24m"].agg(["count", "mean"]).round(3))
    for text in args.check:
        when = datetime.strptime(text, "%Y-%m").replace(tzinfo=UTC)
        print(f"leakage check {text}: {check_leakage(args.raw, history, when)} rows identical")


if __name__ == "__main__":
    main()
