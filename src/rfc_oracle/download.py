"""Download the Datatracker tables needed to build snapshots.

Each API page is stored as its own gzip file, so an interrupted run resumes
where it stopped. Event tables are bounded by a fixed snapshot time so that
pages do not shift while the download is running.
"""

import argparse
import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://datatracker.ietf.org/api/v1/doc/"
PAGE = 1000
WORKERS = 4
SNAPSHOT = "2026-12-22T00:00:00Z"

EVENT = ("id", "doc", "time", "type", "rev", "desc")
LINK = ("id", "source", "target")

# name: (endpoint, filters, fields kept)
TABLES = {
    "drafts": (
        "document",
        {"type": "draft"},
        ("id", "name", "title", "abstract", "group", "stream", "ad", "rev", "pages", "time"),
    ),
    "new_revision": ("docevent", {"type": "new_revision", "time__lt": SNAPSHOT}, EVENT),
    "changed_state": (
        "statedocevent",
        {"time__lt": SNAPSHOT},
        (*EVENT, "state", "state_type"),
    ),
    "expired": ("docevent", {"type": "expired_document", "time__lt": SNAPSHOT}, EVENT),
    "published_rfc": ("docevent", {"type": "published_rfc", "time__lt": SNAPSHOT}, EVENT),
    "iesg_approved": ("docevent", {"type": "iesg_approved", "time__lt": SNAPSHOT}, EVENT),
    "iesg_started": ("docevent", {"type": "started_iesg_process", "time__lt": SNAPSHOT}, EVENT),
    "became_rfc": ("relateddocument", {"relationship": "became_rfc"}, LINK),
    "replaces": ("relateddocument", {"relationship": "replaces"}, LINK),
    "authors": ("documentauthor", {}, ("id", "document", "person", "order")),
    # Metadata as first submitted, which is safe to use at any later cutoff.
    "first_version": (
        "dochistory",
        {"doc__type": "draft", "rev": "00"},
        ("id", "name", "time", "title", "abstract", "group", "stream", "pages"),
    ),
    "first_authors": (
        "dochistoryauthor",
        {"document__rev": "00"},
        ("id", "document", "person", "order"),
    ),
}


def fetch(endpoint, params, tries=5):
    query = urllib.parse.urlencode({**params, "format": "json"})
    request = urllib.request.Request(
        f"{BASE}{endpoint}/?{query}", headers={"User-Agent": "python-urllib"}
    )
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if attempt == tries - 1:
                raise
        time.sleep(5 * 2**attempt)


def save_page(folder, spec, offset):
    path = folder / f"{offset:07d}.json.gz"
    if path.exists():
        return
    endpoint, filters, fields = spec
    page = fetch(endpoint, {**filters, "order_by": "id", "limit": PAGE, "offset": offset})
    rows = [{field: row.get(field) for field in fields} for row in page["objects"]]
    partial = path.with_suffix(".part")
    with gzip.open(partial, "wt", encoding="utf-8") as handle:
        json.dump(rows, handle)
    partial.replace(path)


def read_table(raw, name):
    """Return the rows of a downloaded table, deduplicated by id."""
    rows = {}
    for path in sorted((Path(raw) / name).glob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for row in json.load(handle):
                rows[row["id"]] = row
    return list(rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw"))
    parser.add_argument("--tables", nargs="+", choices=TABLES, default=list(TABLES))
    args = parser.parse_args()

    totals = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = []
        for name in args.tables:
            endpoint, filters, _ = TABLES[name]
            totals[name] = fetch(endpoint, {**filters, "limit": 1})["meta"]["total_count"]
            folder = args.out / name
            folder.mkdir(parents=True, exist_ok=True)
            for offset in range(0, totals[name], PAGE):
                jobs.append(pool.submit(save_page, folder, TABLES[name], offset))
        for job in jobs:
            job.result()

    short = False
    for name, total in totals.items():
        got = len(read_table(args.out, name))
        short |= got < total
        print(f"{name}: {got} of {total}{'' if got >= total else ' INCOMPLETE'}")
    raise SystemExit(short)


if __name__ == "__main__":
    main()
