# rfc-oracle

Most Internet-Drafts never become RFCs. This project forecasts which ones will within
24 months, including expired drafts that come back.

**[Browse this week's forecasts](https://yash-awasthi.github.io/rfc-oracle/)** for every live draft.

On drafts from 2022 to 2024 that it had never seen, it ranked future RFCs far better than the usual
rule of thumb (a `draft-ietf-` name and at least three revisions). PR-AUC, higher is better:

| Drafts | Became RFCs | Rule of thumb | This model |
|---|---|---|---|
| Individual | 3.2% | 0.033 | 0.378 |
| Working group | 23.2% | 0.239 | 0.547 |
| IESG review | 78.2% | 0.797 | 0.909 |
| Dormant | 1.2% | 0.038 | 0.209 |

The test was run once, after the design was fixed. Forecasts run somewhat high, and a single boosted
classifier comes close to the full six-model average. The [model card](docs/model-card.md) lists the
limits.

## Example

    $ uv run rfc-oracle draft-ietf-dkim-dkim2-spec
    draft-ietf-dkim-dkim2-spec
      chance of becoming an RFC within 24 months: 50%
      state: adopted; 23% of such drafts made it
      the six models range from 37% to 62%
        raises it: days since adoption: 272
        raises it: days since last revision: 1
        raises it: revisions in the last year: 17

Give several names, or `--file names.txt`, for a batch. `--json` prints JSON.

## Setup

    uv sync
    uv run python -m rfc_oracle.download
    uv run python -m rfc_oracle.snapshots
    uv run python -m rfc_oracle.train

The download comes from the public IETF Datatracker API, needs no key, and resumes if interrupted.

To reproduce the evaluation:

    uv run python -m rfc_oracle.baselines
    uv run python -m rfc_oracle.backtest 2013-01 2013-07 2014-01    # and later dates to 2020-01
    uv run python -m rfc_oracle.combine
    uv run python -m rfc_oracle.final_test
    uv run pytest

## Weekly forecasts

A scheduled job forecasts every live draft each Monday with the same frozen model. Dated files go in
`site/forecasts`, are never rewritten, and are scored on the site as outcomes arrive. The model and
its base data are in the `model-v1` release.

Version 2 also uses mailing list discussion, partly through a small fine-tuned language model. It did
slightly better on past dates (log loss 0.1943 against 0.1990). Its forecasts for the same drafts go
in `site/forecasts_v2`, and the public record will show whether the gain is real. Its files are in the
`model-v2` release. See [docs/07-mailing-lists.md](docs/07-mailing-lists.md).

Version 3 also uses the Independent Submission, IRTF and IAB stream states, and corrects forecasts for
recent publication rates (log loss 0.1847 on past dates). Its forecasts are in `site/forecasts_v3` and
its model in the `model-v3` release. See [docs/08-version-3.md](docs/08-version-3.md).

Paths can be set with `RFC_ORACLE_RAW`, `RFC_ORACLE_MODEL` and `RFC_ORACLE_SITE`, and for
version 2 `RFC_ORACLE_MODEL_V2`, `RFC_ORACLE_READER_DIR` and `RFC_ORACLE_MAIL_INDEX`.

## Documents

- [docs/explained.md](docs/explained.md): the whole project in plain language
- [docs/01-idea.md](docs/01-idea.md): the problem, who it helps, and related work
- [docs/02-data.md](docs/02-data.md): sources, counts and known traps
- [docs/03-cleaning.md](docs/03-cleaning.md): how raw events become training rows
- [docs/04-model.md](docs/04-model.md): the revivable multi-state hazard model
- [docs/05-evaluation.md](docs/05-evaluation.md): splits, baselines, metrics and the pass criteria
- [docs/06-roadmap.md](docs/06-roadmap.md): what is done and what comes next
- [docs/model-card.md](docs/model-card.md): performance, limits and suitable use
- [docs/07-mailing-lists.md](docs/07-mailing-lists.md): version 2, using mailing list discussion

## Licence

MIT. The data comes from the IETF Datatracker.
