# Model card

## What it does

Given the name of a live Internet-Draft, it estimates the probability that the draft, or a draft that
replaces it, is published as an RFC within 24 months.

The forecast is a plain average, in log-odds, of six models: two boosted classifiers, two revivable
path models, a path model with final expiry, and a neural path model.

## Training data

About 153,000 rows from the public IETF Datatracker, one per live draft every six months from January
2004. The evaluated version was fitted on outcomes known by January 2022. The version used by the
command-line tool has the same design, fitted on outcomes known by 22 December 2026. That version has
not been scored, because its outcomes have not happened yet.

## Performance

On January 2022 to July 2024, run once after the design was fixed:

| Drafts | Became RFCs | PR-AUC, rule of thumb | PR-AUC, this model |
|---|---|---|---|
| Individual | 3.2% | 0.033 | 0.378 |
| Adopted | 23.2% | 0.239 | 0.547 |
| IESG review | 78.2% | 0.797 | 0.909 |
| Dormant | 1.2% | 0.038 | 0.209 |

A single boosted classifier comes close on everything except individual drafts. See
[05-evaluation.md](05-evaluation.md).

## Limits

- **Forecasts run high.** Fewer drafts are published now than in the training years. In the test,
  adopted drafts were given 30% on average and 23% were published.
- **It does not see the Independent Submission, IRTF or IAB publication process.** Drafts far along
  those routes, outside the IESG, are probably rated too low.
- It covers drafts revised within the last two years. It refuses published, replaced and older ones.
- It does not read the draft or the mailing lists, only the title and abstract as first submitted.
- Links between renamed drafts are undated and assumed known once both drafts exist. Late links could
  make past results look slightly better than they would have been.
- Author and working group figures date from the last bulk download. The draft's own history is live.
- The listed drivers explain one of the six models, and describe association, not cause.

## Use

Suitable for prioritising which drafts to watch. Not suitable for judging the technical quality of a
draft or its authors, or as the only basis for a decision. Author track record is an input, so new
authors may be rated lower whatever the merit of their work.
