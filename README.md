# rfc-oracle

Most Internet-Drafts never become RFCs. This project forecasts which ones will within 24 months,
including expired drafts that come back.

**[Browse this week's forecasts](https://yash-awasthi.github.io/rfc-oracle/)** for every live draft,
or **[read the technical report](docs/09-report.md)**.

![PR-AUC by draft state on the 2022 to 2024 test](docs/figures/test-ranking.png)

The test covers drafts from 2022 to 2024 and was run once, after the design was fixed.

## What worked and what did not

| Worked | Did not, or less than hoped |
|---|---|
| Far better ranking than the usual rule of thumb | A single classifier comes close to the six-model average |
| Following renamed and revived drafts | Modelling revival did not clearly improve accuracy |
| Adding other publication streams, the largest later gain | A language model added less than counting messages |
| Writing pass rules before seeing results | Forecasts ran high, and only one of two corrections passed |

## Three versions, published side by side

| Version | Adds | Log loss on 2015 to 2020, lower is better |
|---|---|---|
| 1 | six models on revision history, stage, authors and group | 0.1990 |
| 2 | mailing list discussion, counted and read by a small language model | 0.1943 |
| 3 | other publication streams and a downward correction | 0.1847 |

Versions 2 and 3 were designed on these dates, so their advantage is not confirmed. Every Monday all
three forecast the same drafts. The dated files are never rewritten, and are scored on the site as
drafts are published.

## Example

    $ uv run rfc-oracle draft-ietf-dkim-dkim2-spec
    draft-ietf-dkim-dkim2-spec
      chance of becoming an RFC within 24 months: 50%
      state: adopted; 23% of such drafts made it
      the six models range from 37% to 62%
        raises it: days since adoption: 272
        raises it: days since last revision: 1
        raises it: revisions in the last year: 17

The command uses version 1. Give several names, or `--file names.txt`, for a batch. `--json` prints
JSON.

## Try it

With the [GitHub CLI](https://cli.github.com/) and [uv](https://docs.astral.sh/uv/):

    uv sync
    gh release download model-v1 --pattern forecaster.joblib --dir models
    gh release download model-v1 --pattern raw.tar.gz --dir data
    tar -xzf data/raw.tar.gz -C data
    uv run rfc-oracle draft-ietf-dkim-dkim2-spec

The model file is a Python pickle, which can run code when loaded. Only load files you trust.

## Build it from scratch

    uv sync
    uv run python -m rfc_oracle.download
    uv run python -m rfc_oracle.snapshots
    uv run python -m rfc_oracle.train

The download comes from the public IETF Datatracker API, needs no key, and resumes if interrupted.
Please keep load on IETF services low, and tell IETF operations staff before large downloads.

To reproduce the version 1 evaluation:

    uv run python -m rfc_oracle.baselines
    uv run python -m rfc_oracle.backtest 2013-01 2013-07 2014-01    # and later dates to 2020-01
    uv run python -m rfc_oracle.combine
    uv run python -m rfc_oracle.final_test
    uv run pytest

Versions 2 and 3 are reproduced as described in [docs/07-mailing-lists.md](docs/07-mailing-lists.md)
and [docs/08-version-3.md](docs/08-version-3.md).

## Weekly job

Models are frozen. Version 1 and its base data are in the `model-v1` release, versions 2 and 3 in
`model-v2` and `model-v3`. Forecast files are in `site/forecasts`, `site/forecasts_v2` and
`site/forecasts_v3`.

Paths can be set with `RFC_ORACLE_RAW`, `RFC_ORACLE_MODEL`, `RFC_ORACLE_SITE`,
`RFC_ORACLE_MODEL_V2`, `RFC_ORACLE_MODEL_V3`, `RFC_ORACLE_READER_DIR` and `RFC_ORACLE_MAIL_INDEX`.

## Documents

- [docs/09-report.md](docs/09-report.md): the technical report
- [docs/explained.md](docs/explained.md): the whole project in plain language
- [docs/model-card.md](docs/model-card.md): performance, limits and suitable use
- [docs/01-idea.md](docs/01-idea.md) to [docs/08-version-3.md](docs/08-version-3.md): the working
  notes, including rules written before results

## Licence

MIT. The data comes from the IETF Datatracker and mail archive.
