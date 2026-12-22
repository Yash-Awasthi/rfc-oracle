"""Prepare what the language model reads: recent discussion of a draft, with identities hidden."""

import argparse
import gzip
import json
import os
import re
from pathlib import Path

import pandas as pd

from rfc_oracle.discussion import DRAFT, load_messages
from rfc_oracle.mail_text import latest
from rfc_oracle.models import STEPS
from rfc_oracle.snapshots import History

PER_MESSAGE = 600
RFC_NUMBER = re.compile(r"\brfc[ -]?\d+(bis)?\b|\bstd ?\d+\b|\bbcp ?\d+\b", re.IGNORECASE)


def hide(text, groups):
    """Replace draft names, RFC numbers and the draft's own group names with placeholders."""
    text = re.sub(DRAFT.pattern + r"(\.txt)?", " this draft ", text, flags=re.IGNORECASE)
    text = RFC_NUMBER.sub(" a standard ", text)
    for group in groups:
        text = re.sub(rf"\b{re.escape(group)}\b", " the group ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def group_names(names, sources):
    parts = [name.split("-") for name in names]
    found = {p[2] for p in parts if len(p) > 3} | set(sources)
    return sorted((g for g in found if len(g) > 1), key=len, reverse=True)


def compose(state, found, subjects, bodies, names, when):
    """One text for a draft: its state, then messages from newest to oldest."""
    groups = group_names(names, {message[6][0] for message in found})
    voices: dict[str, str] = {}
    lines = [f"state: {state}."]
    for message in found:
        voice = voices.setdefault(message[1], f"person {len(voices) + 1}")
        subject = re.sub(
            r"^((re|fwd?|aw): *|\[[^]]*\] *)+", "", subjects[message[6]], flags=re.IGNORECASE
        )
        body = bodies.get(message[6], "")[:PER_MESSAGE]
        days = (when - message[0]).days
        lines.append(f"{days} days ago, {voice}: {hide(subject, groups)}. {hide(body, groups)}")
    return "\n".join(lines)


def read_lines(folder, field):
    values = {}
    for path in folder.glob("*.jsonl.gz"):
        source = path.name.removesuffix(".jsonl.gz")
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                values[source, row["uid"]] = row[field]
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(os.environ.get("RFC_ORACLE_MAIL", "data/mail/headers"))
    parser.add_argument("--mail", type=Path, default=default)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--first", default="2008-01")
    parser.add_argument("--last", default="2020-01")
    parser.add_argument("--out", type=Path, default=Path("data/reader_inputs.parquet"))
    args = parser.parse_args()

    messages, history = load_messages(args.mail), History(args.raw)
    subjects = read_lines(args.mail, "subject")
    bodies = read_lines(args.mail.parent / "text", "text")
    states = [f"state_{k}" for k in range(1, STEPS + 1)]
    rows = pd.read_parquet(args.data, columns=["name", "cutoff", "state", "rfc_24m", *states])
    low, high = (pd.Timestamp(f"{t}-01", tz="UTC") for t in (args.first, args.last))
    rows = rows[rows["cutoff"].between(low, high)].reset_index(drop=True)

    texts, missing, used = [], 0, 0
    for name, when, state in zip(
        rows["name"], rows["cutoff"].dt.to_pydatetime(), rows["state"], strict=True
    ):
        names = history.reach(name, history.replaced, when)
        found = latest(messages, names, when)
        used += len(found)
        missing += sum(message[6] not in bodies for message in found)
        texts.append(compose(state, found, subjects, bodies, names, when) if found else None)
    rows["text"] = texts
    rows = rows[rows["text"].notna()]
    rows.to_parquet(args.out, index=False)
    print(f"{len(rows)} rows with discussion; text missing for {missing} of {used} messages")


if __name__ == "__main__":
    main()
