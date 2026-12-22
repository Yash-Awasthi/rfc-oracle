"""Forecast whether Internet-Drafts will become RFCs within 24 months."""

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd

from rfc_oracle.download import PAGE, TABLES, fetch
from rfc_oracle.revivals import doc_name
from rfc_oracle.snapshots import MAX_SILENCE, History

DRIVER_NAMES = {
    "adopted": "working group or research group draft",
    "revisions": "revisions, including earlier names",
    "revisions_1y": "revisions in the last year",
    "own_revisions": "revisions under this name",
    "age_days": "days since first submission",
    "silence_days": "days since last revision",
    "median_gap_days": "typical days between revisions",
    "last_gap_days": "days between the last two revisions",
    "past_lapses": "times it went dormant before",
    "ancestors": "earlier drafts it replaced",
    "iesg_stage": "IESG stage (0 to 7)",
    "days_in_iesg_stage": "days in this IESG stage",
    "past_iesg_events": "IESG state changes so far",
    "wg_stage": "working group stage (-2 to 8)",
    "wg_stage_max": "furthest working group stage",
    "author_rfcs_max": "RFCs by its most published author",
    "author_success_max": "best author success rate",
    "wg_known": "name matches a working group",
    "wg_success": "group's share of drafts published",
    "wg_rfcs_3y": "group's RFCs in three years",
    "wg_submissions_2y": "group's IESG submissions in two years",
}


class DraftError(Exception):
    """The draft cannot be forecast; the message says why."""


def fetch_live(names):
    """Current Datatracker rows for these drafts and the drafts they replaced or became."""
    tables = {}

    def collect(table, **where):
        endpoint, filters, fields = TABLES[table]
        # Live lookups must see events newer than the bulk download.
        filters = {key: value for key, value in filters.items() if key != "time__lt"}
        page = fetch(endpoint, {**filters, **where, "limit": PAGE})
        rows = [{field: row.get(field) for field in fields} for row in page["objects"]]
        return table, rows

    def run(requests):
        with ThreadPoolExecutor(4) as pool:
            for table, rows in pool.map(lambda r: collect(r[0], **r[1]), requests):
                tables.setdefault(table, []).extend(rows)

    run(
        [("drafts", {"name": n}) for n in names]
        + [("replaces", {"source__name": n}) for n in names]
        + [("replaces", {"target__name": n}) for n in names]
        + [("became_rfc", {"source__name": n}) for n in names]
    )
    linked = {doc_name(row[side]) for row in tables["replaces"] for side in ("source", "target")}
    everyone = sorted(linked | set(names))
    rfcs = {doc_name(row["target"]) for row in tables["became_rfc"]}
    run(
        [("new_revision", {"doc__name": n}) for n in everyone]
        + [("changed_state", {"doc__name": n}) for n in everyone]
        + [("first_version", {"name": n}) for n in names]
        + [("first_authors", {"document__name": n}) for n in names]
        + [("published_rfc", {"doc__name": n}) for n in rfcs]
    )
    return tables


def check(history, name, exists, now):
    """Raise DraftError if the draft is outside what the model was built for."""
    if not exists or name not in history.revisions:
        raise DraftError("not found on Datatracker")
    if name in history.published:
        raise DraftError(f"already an RFC, published {history.published[name]:%Y-%m-%d}")
    if not history.is_head(name, now):
        newer = ", ".join(sorted(new for _, new in history.replaced_by[name]))
        raise DraftError(f"replaced by {newer}")
    silence = history.describe(name, now)["silence_days"]
    if silence > MAX_SILENCE.days:
        raise DraftError(f"untouched for {silence} days; the model covers up to {MAX_SILENCE.days}")


def forecast(names, forecaster, raw, now):
    live = fetch_live(names)
    history = History(raw, extra=live)
    exists = {row["name"] for row in live["drafts"]}
    errors, rows = {}, []
    for name in names:
        try:
            check(history, name, name in exists, now)
        except DraftError as error:
            errors[name] = str(error)
            continue
        first = history.first_version.get(name)
        rows.append(
            history.describe(name, now)
            | history.context(name, now)
            | {"name": name, "text": f"{first['title']} {first['abstract']}" if first else ""}
        )
    results = {}
    if rows:
        frame = pd.DataFrame(rows)
        chance, each = forecaster.predict(frame)
        pushes = forecaster.drivers(frame)
        for i, row in enumerate(rows):
            top = pushes.iloc[i].sort_values(key=abs, ascending=False).head(5)
            results[row["name"]] = {
                "state": row["state"],
                "rfc_within_24_months": round(float(chance[i]), 3),
                "model_range": [
                    round(float(each.iloc[i].min()), 3),
                    round(float(each.iloc[i].max()), 3),
                ],
                "recent_rate_for_state": round(forecaster.recent_rates[row["state"]], 3),
                "drivers": [
                    {
                        "feature": DRIVER_NAMES.get(str(key), str(key).replace("_", " ")),
                        "value": row.get(str(key)),
                        "effect": "raises" if push > 0 else "lowers",
                    }
                    for key, push in top.items()
                ],
            }
    return {name: results.get(name, {"error": errors.get(name)}) for name in names}


def show(name, result):
    print(name)
    if "error" in result:
        print(f"  no forecast: {result['error']}\n")
        return
    low, high = result["model_range"]
    print(f"  chance of becoming an RFC within 24 months: {result['rfc_within_24_months']:.0%}")
    print(
        f"  state: {result['state']}; {result['recent_rate_for_state']:.0%} of such drafts made it"
    )
    print(f"  the six models range from {low:.0%} to {high:.0%}")
    for driver in result["drivers"]:
        value = driver["value"]
        value = f"{value:.2f}" if isinstance(value, float) else value
        if value is None and driver["feature"] != "title and abstract":
            value = "none"
        detail = "" if value is None else f": {value}"
        print(f"    {driver['effect']} it: {driver['feature']}{detail}")
    print()


def main():
    parser = argparse.ArgumentParser(prog="rfc-oracle", description=__doc__)
    parser.add_argument("drafts", nargs="*", help="draft names, such as draft-ietf-quic-multipath")
    parser.add_argument("--file", type=Path, help="text file with one draft name per line")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument(
        "--raw", type=Path, default=Path(os.environ.get("RFC_ORACLE_RAW", "data/raw"))
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=Path(os.environ.get("RFC_ORACLE_MODEL", "models/forecaster.joblib")),
    )
    args = parser.parse_args()

    names = args.drafts + (args.file.read_text(encoding="utf-8").split() if args.file else [])
    names = list(dict.fromkeys(re.sub(r"(-\d\d)?(\.txt)?$", "", n.strip().lower()) for n in names))
    if not names:
        parser.error("give at least one draft name or --file")
    if not args.model.exists() or not args.raw.exists():
        parser.error("run rfc_oracle.download, rfc_oracle.snapshots and rfc_oracle.train first")

    forecaster = joblib.load(args.model)
    results = forecast(names, forecaster, args.raw, datetime.now(UTC))
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for name, result in results.items():
            show(name, result)
        print(f"Trained on data to {forecaster.as_of:%Y-%m-%d}. Past forecasts ran somewhat high.")
    sys.exit(all("error" in result for result in results.values()))


if __name__ == "__main__":
    main()
