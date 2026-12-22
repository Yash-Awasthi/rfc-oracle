"""Download message headers from the IETF mailing list archive, one file per list.

Senders are stored only as hashes. Set RFC_ORACLE_IMAP_USER and RFC_ORACLE_IMAP_PASSWORD to log in
with an account; the archive also accepts anonymous access.
"""

import argparse
import email
import email.header
import email.policy
import gzip
import hashlib
import imaplib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from rfc_oracle.download import PAGE, fetch

HOST = "imap.ietf.org"
ROOT = "Shared Folders/"
BATCH = 500
WORKERS = 3
FIELDS = "DATE FROM SUBJECT MESSAGE-ID IN-REPLY-TO REFERENCES"


def connect():
    server = imaplib.IMAP4_SSL(HOST, 993, timeout=120)
    server.login(
        os.environ.get("RFC_ORACLE_IMAP_USER", "anonymous"),
        os.environ.get("RFC_ORACLE_IMAP_PASSWORD", "anonymous"),
    )
    return server


def working_group_lists():
    """List name to working or research group names, from Datatracker."""
    lists: dict[str, list[str]] = {}
    for kind in ("wg", "rg"):
        offset = 0
        while True:
            page = fetch("../group/group", {"type": kind, "limit": PAGE, "offset": offset})[
                "objects"
            ]
            for group in page:
                address = (group.get("list_email") or "").strip().lower()
                if "@" in address:
                    lists.setdefault(address.split("@")[0], []).append(group["acronym"])
            if len(page) < PAGE:
                break
            offset += PAGE
    return lists


def folders(server):
    found = {}
    for line in server.list('""', '"*"')[1]:
        match = re.search(rf'"({re.escape(ROOT)}([^"]+))"$', line.decode())
        if match:
            found[match.group(2).lower()] = match.group(1)
    return found


def parse(raw):
    message = email.message_from_bytes(raw, policy=email.policy.compat32)

    def text(name):
        return " ".join(str(message.get(name, "")).split())

    try:
        date = parsedate_to_datetime(text("Date")).isoformat()
    except (TypeError, ValueError):
        date = None
    subject = text("Subject")
    try:
        subject = str(email.header.make_header(email.header.decode_header(subject)))
    except (LookupError, UnicodeError, ValueError):
        pass
    sender = parseaddr(text("From"))[1].lower()
    return {
        "date": date,
        "subject": subject,
        "sender": hashlib.sha256(sender.encode()).hexdigest()[:16] if sender else None,
        "id": text("Message-ID"),
        "parent": (text("In-Reply-To") or text("References")).split(" ")[-1],
    }


def fetch_headers(server, wanted, by_uid=False):
    """Parsed headers for a range of messages in the selected folder."""
    parts = f"(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS ({FIELDS})])"
    items = (server.uid("fetch", wanted, parts) if by_uid else server.fetch(wanted, parts))[1]
    rows = []
    for item in items:
        if not isinstance(item, tuple):
            continue
        info = item[0].decode()
        uid = re.search(r"UID (\d+)", info)
        received = re.search(r'INTERNALDATE "([^"]+)"', info)
        rows.append(
            parse(item[1])
            | {
                "uid": int(uid.group(1)) if uid else None,
                "received": received.group(1) if received else None,
            }
        )
    return rows


def save_list(name, folder, out):
    path = out / f"{name}.jsonl.gz"
    if path.exists():
        return 0
    server = connect()
    try:
        status, data = server.select(f'"{folder}"', readonly=True)
        if status != "OK":
            raise RuntimeError(f"{folder}: {data}")
        total, saved = int(data[0]), 0
        partial = path.with_suffix(".part")
        with gzip.open(partial, "wt", encoding="utf-8") as handle:
            for start in range(1, total + 1, BATCH):
                wanted = f"{start}:{min(start + BATCH - 1, total)}"
                rows = fetch_headers(server, wanted)
                handle.writelines(json.dumps(row) + "\n" for row in rows)
                saved += len(rows)
        if saved < 0.99 * total:
            raise RuntimeError(f"{folder}: saved {saved} of {total}")
        partial.replace(path)
        return saved
    finally:
        server.logout()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=Path(os.environ.get("RFC_ORACLE_MAIL", "data/mail/headers"))
    )
    parser.add_argument("--lists", nargs="+", help="only these lists")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    groups = working_group_lists()
    (args.out.parent / "lists.json").write_text(json.dumps(groups, indent=1), encoding="utf-8")
    server = connect()
    available = folders(server)
    server.logout()
    chosen = {n: f for n, f in available.items() if n in (args.lists or groups)}
    print(f"{len(groups)} group lists, {len(chosen)} in the archive", flush=True)

    def run(item):
        try:
            return item[0], save_list(*item, args.out), None
        except (OSError, RuntimeError, imaplib.IMAP4.error) as error:
            return item[0], 0, str(error)[:200]

    total, failed = 0, []
    with ThreadPoolExecutor(WORKERS) as pool:
        for done, (name, count, error) in enumerate(pool.map(run, chosen.items()), 1):
            total += count
            if error:
                failed.append(name)
                print(f"{name}: {error}", flush=True)
            if done % 50 == 0:
                print(f"{done} lists, {total} messages", flush=True)
    print(f"finished: {total} new messages, {len(failed)} lists failed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
