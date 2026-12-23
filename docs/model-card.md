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

## Version 2

Version 2 adds counts of mailing list discussion and the scores of a small language model that reads
it. On past dates from 2015 to 2020 its log loss was 0.1943, against 0.1990 for version 1. Those dates
were used to choose the design, and the 2022 to 2024 test was not run on it, so its advantage is not
yet confirmed. Both versions are published weekly to settle that. The command-line tool uses
version 1.

Its language model sees messages with draft, group and sender names removed, but the topic can still
give a draft away. It reads only discussion on group lists, so drafts discussed elsewhere look silent.

## Version 3

Version 3 adds the state of a draft on the Independent Submission, IRTF or IAB stream to version 2,
and shifts every forecast down by a fixed amount taken from recent publication rates. On the same past
dates its log loss was 0.1847. Those dates have now been used to choose two designs, so the public
record is the only fair comparison. See [08-version-3.md](08-version-3.md).

## Limits

- **Forecasts run high.** Fewer drafts are published now than in the training years. In the test,
  adopted drafts were given 30% on average and 23% were published.
- **Versions 1 and 2 do not see the Independent Submission, IRTF or IAB publication process.** Drafts far along
  those routes, outside the IESG, are probably rated too low.
- It covers drafts revised within the last two years. It refuses published, replaced and older ones.
- Version 1 does not read the draft or the mailing lists, only the title and abstract as first submitted.
- Links between renamed drafts are undated and assumed known once both drafts exist. Late links could
  make past results look slightly better than they would have been.
- Author and working group figures date from the last bulk download. The draft's own history is live.
- The listed drivers explain one of the six models, and describe association, not cause.

## Use

Suitable for prioritising which drafts to watch. Not suitable for judging the technical quality of a
draft or its authors, or as the only basis for a decision. Author track record is an input, so new
authors may be rated lower whatever the merit of their work.
