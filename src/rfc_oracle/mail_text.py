"""Download the text of the messages the language model will read, and nothing else.

Quoted text, signatures and addresses are removed before saving. The output stays local.
"""

import argparse
import email
import email.policy
import gzip
import imaplib
import json
import os
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pandas as pd

from rfc_oracle.discussion import load_messages
from rfc_oracle.mail import connect, folders
from rfc_oracle.snapshots import History

PER_ROW = 8
KEEP = 1500
FETCH_BYTES = 12000
BATCH = 200
WORKERS = 3


def latest(messages, names, when, count=PER_ROW):
    """The most recent human messages about a draft in the year before `when`, newest first."""
    seen = {}
    for name in names:
        known = messages.get(name, [])
        start = bisect_left(known, when - timedelta(days=365), key=lambda m: m[0])
        for message in known[start : bisect_right(known, when, key=lambda m: m[0])]:
            seen[message[2]] = message
    return sorted(seen.values(), key=lambda m: (m[0], m[2]), reverse=True)[:count]


def clean(text):
    lines = []
    for line in text.replace("\r", "").split("\n"):
        if re.match(r"^(-- ?|_{10,}|-{5,} ?(original|forwarded).*)$", line.strip(), re.IGNORECASE):
            break
        if line.lstrip().startswith((">", "|")) or re.search(r"(wrote|writes|écrit) ?:\s*$", line):
            continue
        lines.append(line)
    text = re.sub(r"<[^>]*@[^>]*>|\S+@\S+", " ", " ".join(lines))
    text = re.sub(r"https?://\S+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:KEEP]


def plain_text(header, body):
    """First plain text part of a message whose body may have been cut short."""
    message = email.message_from_bytes(header.strip() + b"\r\n\r\n" + body)
    for part in message.walk():
        if part.get_content_type() == "text/plain":
            raw = part.get_payload(decode=True)
            if isinstance(raw, bytes):
                try:
                    return raw.decode(part.get_content_charset() or "utf-8", "replace")
                except LookupError:
                    return raw.decode("utf-8", "replace")
    return ""


def fetch_texts(server, wanted):
    """Cleaned text by uid for messages in the selected folder."""
    texts = {}
    parts = (
        "(BODY.PEEK[HEADER.FIELDS (CONTENT-TYPE CONTENT-TRANSFER-ENCODING)] "
        f"BODY.PEEK[TEXT]<0.{FETCH_BYTES}>)"
    )
    for start in range(0, len(wanted), BATCH):
        batch = ",".join(map(str, wanted[start : start + BATCH]))
        pieces: dict[int, dict[str, bytes]] = defaultdict(dict)
        uid = None
        for item in server.uid("fetch", batch, parts)[1]:
            if not isinstance(item, tuple):
                continue
            info = item[0].decode(errors="replace")
            if match := re.search(r"UID (\d+)", info):
                uid = int(match.group(1))
            if uid is not None:
                pieces[uid]["header" if "HEADER" in info else "body"] = item[1]
        for uid, piece in pieces.items():
            texts[uid] = clean(plain_text(piece.get("header", b""), piece.get("body", b"")))
    return texts


def fetch_list(name, folder, uids, out):
    path = out / f"{name}.jsonl.gz"
    done = set()
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            done = {json.loads(line)["uid"] for line in handle}
    wanted = sorted(set(uids) - done)
    if not wanted:
        return 0
    server = connect()
    try:
        if server.select(f'"{folder}"', readonly=True)[0] != "OK":
            raise RuntimeError(f"cannot open {folder}")
        rows = [{"uid": u, "text": t} for u, t in fetch_texts(server, wanted).items()]
    finally:
        server.logout()
    with gzip.open(path, "at", encoding="utf-8") as handle:
        handle.writelines(json.dumps(row) + "\n" for row in rows)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(os.environ.get("RFC_ORACLE_MAIL", "data/mail/headers"))
    parser.add_argument("--mail", type=Path, default=default)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--data", type=Path, default=Path("data/snapshots.parquet"))
    parser.add_argument("--first", default="2012-01")
    parser.add_argument("--lists", nargs="+", help="only these lists")
    args = parser.parse_args()
    out = args.mail.parent / "text"
    out.mkdir(parents=True, exist_ok=True)

    messages, history = load_messages(args.mail), History(args.raw)
    rows = pd.read_parquet(args.data, columns=["name", "cutoff"])
    rows = rows[rows["cutoff"] >= pd.Timestamp(f"{args.first}-01", tz="UTC")]
    needed = defaultdict(set)
    for name, when in zip(rows["name"], rows["cutoff"].dt.to_pydatetime(), strict=True):
        for message in latest(messages, history.reach(name, history.replaced, when), when):
            source, uid = message[6]
            needed[source].add(uid)
    if args.lists:
        needed = {name: needed[name] for name in args.lists}
    print(f"{sum(map(len, needed.values()))} messages in {len(needed)} lists", flush=True)

    server = connect()
    available = folders(server)
    server.logout()
    total, failed = 0, 0
    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = [(n, pool.submit(fetch_list, n, available[n], u, out)) for n, u in needed.items()]
        for i, (name, job) in enumerate(jobs, 1):
            try:
                total += job.result()
            except (OSError, RuntimeError, KeyError, imaplib.IMAP4.error) as error:
                failed += 1
                print(f"{name}: {type(error).__name__} {str(error)[:150]}", flush=True)
            if i % 50 == 0:
                print(f"{i} lists, {total} messages", flush=True)
    print(f"finished: {total} new messages, {failed} lists failed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
