# rfc-oracle

Most Internet-Drafts never become RFCs. This project forecasts which ones will, how long they
will take, and which expired drafts are likely to come back.

Status: work in progress. Data, models and backtests work. The final test on 2022 to 2024 has not
been run, and the command-line tool is not built yet.

## Setup

    uv sync
    uv run python -m rfc_oracle.download
    uv run python -m rfc_oracle.snapshots
    uv run python -m rfc_oracle.baselines
    uv run python -m rfc_oracle.backtest 2013-01 2013-07 2014-01    # and later dates to 2020-01
    uv run python -m rfc_oracle.combine
    uv run pytest

The download comes from the public IETF Datatracker API, needs no key, and resumes if interrupted.

## Documents

- [docs/explained.md](docs/explained.md): the whole project in plain language
- [docs/01-idea.md](docs/01-idea.md): the problem, who it helps, and related work
- [docs/02-data.md](docs/02-data.md): sources, counts and known traps
- [docs/03-cleaning.md](docs/03-cleaning.md): how raw events become training rows
- [docs/04-model.md](docs/04-model.md): the revivable multi-state hazard model
- [docs/05-evaluation.md](docs/05-evaluation.md): splits, baselines, metrics and the pass criteria
- [docs/06-roadmap.md](docs/06-roadmap.md): what is done and what comes next
