"""A compact index of which messages discuss which draft, kept up to date from the archive.

The index holds no subjects, text or addresses. Message ids are hashed, and senders are hashed with a
secret key from RFC_ORACLE_SENDER_KEY. That is pseudonymous only: the list and message number lead
back to the message in the public archive.
"""

import argparse
import hashlib
import hmac
import imaplib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from rfc_oracle.discussion import TOPICS, link, read_headers
from rfc_oracle.mail import WORKERS, connect, fetch_headers, folders, working_group_lists

STEP = 500
ATTEMPTS = 3


def sender_key():
    key = os.environ.get("RFC_ORACLE_SENDER_KEY", "")
    if len(key) < 32:
        raise SystemExit("set RFC_ORACLE_SENDER_KEY to a secret of at least 32 characters")
    return key.encode()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def keyed(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()[:16]


def conceal(row, key):
    return row | {
        "id": digest(row["id"]),
        "parent": digest(row["parent"]),
        "sender": keyed(key, row["sender"]) if row["sender"] else None,
    }


class MailIndex:
    """`linked` holds messages per list in archive order; `lists` holds how far each was read."""

    def __init__(self, key):
        self.key, self.linked, self.lists = key, {}, {}

    def add(self, name, rows, validity, last):
        """Continue a list with parsed headers, up to and including uid `last`."""
        linked = self.linked.setdefault(name, [])
        threads = {message[3]: (message[4], message[0]) for message in linked}
        linked += link((conceal(row, self.key) for row in rows), name, threads)
        self.lists[name] = {"uidvalidity": validity, "last_uid": last}

    def restart(self, name):
        self.linked.pop(name, None)
        self.lists.pop(name, None)

    def messages(self):
        for linked in self.linked.values():
            yield from linked

    def save(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        rows = [
            (source, uid, id_, root, " ".join(sorted(names)), when, sender, reply)
            + (sum(flag << i for i, flag in enumerate(topics)),)
            for names, when, sender, id_, root, reply, topics, (source, uid) in self.messages()
        ]
        table = pd.DataFrame(rows, columns=COLUMNS)
        table["time"] = pd.to_datetime(table["time"], utc=True)
        table.to_parquet(folder / "messages.parquet", index=False, compression="zstd")
        state = {"key_check": keyed(self.key, "check"), "lists": self.lists}
        (folder / "lists.json").write_text(json.dumps(state, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, folder, key):
        state = json.loads((folder / "lists.json").read_text(encoding="utf-8"))
        if state["key_check"] != keyed(key, "check"):
            raise SystemExit("RFC_ORACLE_SENDER_KEY is not the key this index was built with")
        index = cls(key)
        index.lists = state["lists"]
        table = pd.read_parquet(folder / "messages.parquet")
        times = [None if pd.isna(t) else t.to_pydatetime() for t in table["time"]]
        fields = [table[c].tolist() for c in COLUMNS if c != "time"]
        for when, (source, uid, id_, root, names, sender, reply, topics) in zip(
            times, zip(*fields, strict=True), strict=True
        ):
            flags = tuple(bool(topics >> i & 1) for i in range(len(TOPICS)))
            sender = sender if isinstance(sender, str) else None
            index.linked.setdefault(source, []).append(
                (set(names.split()), when, sender, id_, root, reply, flags, (source, uid))
            )
        return index


COLUMNS = ["list", "uid", "id", "root", "drafts", "time", "sender", "reply", "topics"]


def positions(server, available):
    """(uidvalidity, last uid) of each folder."""
    found = {}
    for name, folder in available.items():
        status, data = server.status(f'"{folder}"', "(UIDNEXT UIDVALIDITY)")
        text = data[0].decode() if status == "OK" and data[0] else ""
        following = re.search(r"UIDNEXT (\d+)", text)
        validity = re.search(r"UIDVALIDITY (\d+)", text)
        if not following or not validity:
            raise RuntimeError(f"{folder}: no position ({status})")
        found[name] = (int(validity.group(1)), int(following.group(1)) - 1)
    return found


def new_headers(folder, after, last):
    server = connect()
    try:
        if server.select(f'"{folder}"', readonly=True)[0] != "OK":
            raise RuntimeError(f"cannot open {folder}")
        rows = []
        for start in range(after + 1, last + 1, STEP):
            wanted = f"{start}:{min(start + STEP - 1, last)}"
            rows += fetch_headers(server, wanted, by_uid=True)
        return rows
    finally:
        server.logout()


def patiently(action, *args):
    for attempt in range(ATTEMPTS):
        try:
            return action(*args)
        except (OSError, RuntimeError, imaplib.IMAP4.error) as error:
            if attempt == ATTEMPTS - 1:
                raise
            print(f"trying again after {type(error).__name__}", flush=True)
    raise AssertionError


def group_folders(server):
    groups = working_group_lists()
    return {name: folder for name, folder in folders(server).items() if name in groups}


def update(index):
    """Read messages that arrived since the index was built. Any list that fails stops the update."""
    server = connect()
    try:
        available = group_folders(server)
        now = positions(server, available)
    finally:
        server.logout()
    if len(available) < 0.9 * len(index.lists):
        raise RuntimeError(f"only {len(available)} lists found, had {len(index.lists)}")
    behind = []
    for name, (validity, last) in now.items():
        # A new validity number means the archive was renumbered and old positions mean nothing.
        if name in index.lists and index.lists[name]["uidvalidity"] != validity:
            index.restart(name)
        after = index.lists.get(name, {}).get("last_uid", 0)
        if last > after:
            behind.append((name, validity, after, last))
    count = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = [
            pool.submit(patiently, new_headers, available[name], after, last)
            for name, _, after, last in behind
        ]
        for (name, validity, _, last), job in zip(behind, jobs, strict=True):
            rows = job.result()
            index.add(name, rows, validity, last)
            count += len(rows)
    print(f"{count} new messages in {len(behind)} of {len(now)} lists", flush=True)


def build(headers, key):
    """Make the index from a bulk download of headers."""
    server = connect()
    try:
        now = positions(server, folders(server))
    finally:
        server.logout()
    index = MailIndex(key)
    for path in sorted(headers.glob("*.jsonl.gz")):
        name = path.name.removesuffix(".jsonl.gz")
        rows = list(read_headers(path))
        last = max((row["uid"] for row in rows if row["uid"]), default=0)
        index.add(name, rows, now[name][0], last)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    env = os.environ.get
    parser.add_argument(
        "--mail", type=Path, default=Path(env("RFC_ORACLE_MAIL", "data/mail/headers"))
    )
    parser.add_argument(
        "--out", type=Path, default=Path(env("RFC_ORACLE_MAIL_INDEX", "data/mail/index"))
    )
    args = parser.parse_args()
    index = build(args.mail, sender_key())
    index.save(args.out)
    print(f"{sum(1 for _ in index.messages())} messages about drafts in {len(index.lists)} lists")


if __name__ == "__main__":
    main()
