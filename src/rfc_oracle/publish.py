"""Record dated forecasts for every live draft, and score earlier ones.

A published file is never rewritten. Paths can be set with RFC_ORACLE_RAW, RFC_ORACLE_MODEL and
RFC_ORACLE_SITE.
"""

import argparse
import csv
import gzip
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd

from rfc_oracle.download import PAGE, TABLES, fetch, read_table
from rfc_oracle.models import LIVE
from rfc_oracle.snapshots import HORIZON_MONTHS, History, add_months, is_adopted

APPENDED = ["new_revision", "changed_state", "published_rfc", "first_version", "first_authors"]
REPLACED = ["became_rfc", "replaces"]
COLUMNS = ["name", "state", "forecast", "classifier", "path_model", "rule_of_thumb"]


def fetch_after(table, last_id):
    """Every row of a table with a higher id, in id order."""
    endpoint, filters, fields = TABLES[table]
    filters = {key: value for key, value in filters.items() if key != "time__lt"}
    rows = []
    while True:
        query = {**filters, "id__gt": last_id, "order_by": "id", "limit": PAGE}
        page = fetch(endpoint, query)["objects"]
        rows += [{field: row.get(field) for field in fields} for row in page]
        if len(page) < PAGE:
            return rows
        last_id = page[-1]["id"]


def write_page(path, rows):
    partial = path.with_suffix(".part")
    with gzip.open(partial, "wt", encoding="utf-8") as handle:
        json.dump(rows, handle)
    partial.replace(path)


def update(raw):
    """Bring a bulk download up to date. Links are fetched again in full, as they can be edited."""
    for table in APPENDED:
        last_id = max(row["id"] for row in read_table(raw, table))
        rows = fetch_after(table, last_id)
        if rows:
            write_page(raw / table / f"after-{last_id}.json.gz", rows)
        print(f"{table}: {len(rows)} new")
    for table in REPLACED:
        rows = fetch_after(table, 0)
        before = len(read_table(raw, table))
        if len(rows) < 0.9 * before:
            raise RuntimeError(f"{table}: got {len(rows)} rows, had {before}; refusing to replace")
        for old in (raw / table).glob("*.json.gz"):
            old.unlink()
        write_page(raw / table / "0000000.json.gz", rows)
        print(f"{table}: {len(rows)} in total")


def forecast_all(history, forecaster, now, describe=None):
    """Forecast every live draft. `describe` adds columns to the rows before the forecast."""
    rows = []
    for name, row in history.rows_at(now).items():
        first = history.first_version.get(name)
        text = f"{first['title']} {first['abstract']}" if first else ""
        rows.append(row | {"name": name, "text": text})
    frame = pd.DataFrame(rows)
    if describe:
        frame = describe(frame)
    chance, each = forecaster.predict(frame)
    rule = [is_adopted(n) and r >= 3 for n, r in zip(frame.name, frame.own_revisions, strict=True)]
    table = pd.DataFrame(
        {
            "name": frame["name"],
            "state": frame["state"],
            "forecast": chance.round(4),
            "classifier": each["direct_recent"].astype(float).round(4),
            "path_model": each["path_recent"].astype(float).round(4),
            "rule_of_thumb": [int(value) for value in rule],
        }
    )
    return table.sort_values(["forecast", "name"], ascending=[False, True])[COLUMNS]


def track_record(folder, history, now):
    """What has happened so far to the drafts in each published file."""
    records = []
    for path in sorted(folder.glob("????-??-??.csv")):
        made = datetime.strptime(path.stem, "%Y-%m-%d").replace(tzinfo=UTC)
        due = add_months(made.replace(day=1), HORIZON_MONTHS).replace(day=min(made.day, 28))
        table = pd.read_csv(path)
        end = min(now, due)
        became = [
            name in history.revisions and history.rfc_after(name, made, end) is not None
            for name in table["name"]
        ]
        record = {
            "date": path.stem,
            "drafts": len(table),
            "expected_rfcs": round(float(table["forecast"].sum()), 1),
            "rfcs_so_far": sum(became),
            "due": f"{due:%Y-%m-%d}",
            "final": now >= due,
        }
        if record["final"]:
            outcome = pd.Series(became, dtype=float)
            record["brier"] = round(float(((table["forecast"] - outcome) ** 2).mean()), 4)
        records.append(record)
    return records


def publish(raw, model_path, site, now, version="", describe=None):
    folder = site / f"forecasts{version}"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{now:%Y-%m-%d}.csv"
    if target.exists():
        raise FileExistsError(f"{target.name} is already published and is never rewritten")

    history = History(raw)
    table = forecast_all(history, joblib.load(model_path), now, describe)
    table.to_csv(target, index=False, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)

    summary = {
        "generated": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "latest": target.name,
        "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
        "states": {state: int((table["state"] == state).sum()) for state in LIVE},
        "record": track_record(folder, history, now),
    }
    (site / f"summary{version}.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    env = os.environ.get
    parser.add_argument("--raw", type=Path, default=Path(env("RFC_ORACLE_RAW", "data/raw")))
    parser.add_argument(
        "--model", type=Path, default=Path(env("RFC_ORACLE_MODEL", "models/forecaster.joblib"))
    )
    parser.add_argument("--site", type=Path, default=Path(env("RFC_ORACLE_SITE", "site")))
    parser.add_argument("--no-update", action="store_true", help="use the download as it is")
    args = parser.parse_args()
    if not args.no_update:
        update(args.raw)
    now = datetime.now(UTC)
    if (args.site / "forecasts" / f"{now:%Y-%m-%d}.csv").exists():
        print("already published today")
        return
    table = publish(args.raw, args.model, args.site, now)
    print(table.groupby("state")["forecast"].agg(["size", "mean"]).round(3).to_string())


if __name__ == "__main__":
    main()
