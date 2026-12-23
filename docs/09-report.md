# Forecasting which Internet-Drafts become RFCs

A technical report on method, results and limits. Figures are redrawn from saved results by
`scripts/make_figures.py`.

## Summary

- **Task:** the probability that a live Internet-Draft, or a draft replacing it, is published as an
  RFC within 24 months.
- **Main result:** on a test run once after the design was frozen, the model ranked future RFCs far
  better than the common rule of thumb in all four draft states. For individual drafts PR-AUC was
  0.378 against 0.033.
- **Honest comparison:** one gradient-boosted classifier reaches most of that. The six-model average
  is clearly better only for individual drafts.
- **Later versions** add mailing list discussion, other publication streams and a calibration shift.
  Their gains are measured on past dates used to design them and are not yet confirmed.

## 1. Problem

Readers of a draft usually judge its chances by its name and revision count: a working group draft
with several revisions is likely to survive. The question matters to people deciding whether to
implement a draft, or where to spend review effort.

Two properties make it more than a yes or no classification:

- **Drafts come back.** A draft expires after six months without a revision, and can be revived. Of
  8,383 lineages that became RFCs, 45.4% were silent for more than 185 days at least once before IESG
  review, and 13.2% for 180 days beyond that limit.
- **Drafts change names.** Adoption by a working group normally creates a new record. Without
  following `replaces` links, a successful draft looks abandoned.

## 2. Related work

A short search found no project that forecasts draft-to-RFC publication. That is not proof that none
exists. The closest work found:

- Khare and others, [The Web We Weave](https://sodestream.github.io/publications/web-we-weave-icwsm.pdf),
  predict working group adoption with logistic regression.
- McQuistin and others,
  [Characterising the IETF Through the Lens of RFC Deployment](https://sodestream.github.io/publications/characterising-ietf-rfc-deployment.pdf),
  predict whether published RFCs are deployed.
- A talk on draft "mortality" at the IETF 126 meeting of the
  [RASPRG research group](https://datatracker.ietf.org/meeting/126/materials/minutes-126-rasprg-202607231430-00.md)
  studied where drafts stall, with preliminary observations and no forecasting model that the minutes
  describe.

The method is not new. Discrete-time multi-state models are established in survival analysis. What
is offered here is the application, the treatment of expiry as a state a draft can leave, and a dated
public record.

## 3. Data and unit of analysis

Sources are the public Datatracker API and the IETF mail archive. A *snapshot* is one live lineage
at one cutoff date. Cutoffs fall every six months from January 2004, giving 152,740 rows. Each row
carries features as of the cutoff, the state at each later six-month step, and whether publication
happened within 24 months.

States are individual, adopted, IESG review, dormant and RFC. Only RFC is absorbing. A lineage is
dormant after 185 days without a revision unless IESG processing has started.

## 4. Leakage

Most of the effort went here. Every feature is built from events dated at or before the cutoff, and
a test deletes all later events, rebuilds the rows and requires them to be identical. That test is
necessary and not sufficient: it cannot see leaks from *which records exist at all*.

| Leak | How it showed | Response |
|---|---|---|
| Expiry events were recorded mostly for drafts that never returned | Few events in 2012 to 2015; before 2007 almost none for returning drafts | Dormancy redefined from revision gaps |
| Stored first versions survive mostly for failed drafts before April 2012 | 0.2% of rows with one became RFCs, against 24.5% without | Used only from April 2012 |
| A pretrained language model may have read the outcomes | Not observable directly | A model from 2018, identities masked, gain checked separately from 2019 |

The first expiry-based revival figure, 19.3%, was seen before the definition changed. The decision
threshold of 5% did not change, and both definitions pass it.

## 5. Models

Six base models are averaged in log-odds:

- two gradient-boosted classifiers of the 24-month label, one weighting recent years more;
- two revivable path models, likewise;
- a path model in which expiry is final;
- a residual neural network that outputs transition matrices.

A path model estimates `P(state at step k | state at step k-1, k, x)`, where `x` holds only features
known at the cutoff, and sums exactly over all paths for four steps. Nothing about the future is
simulated, and a draft observed for only part of the 24 months still contributes the steps seen.

A learned combiner with calibration by state was tried and did worse than the plain average on
adopted drafts (log loss 0.609 against 0.597), so it was dropped.

## 6. Evaluation protocol

- **Backtest:** 15 past dates from 2013 to 2020, each model fitted only on outcomes known then.
  Scores are reported on the 11 from 2015.
- **Test:** January 2022 to July 2024, run once after the design was committed. It has since informed
  what to work on next, so it is not used to choose anything.
- **Metrics:** PR-AUC within each state, because states differ greatly in base rate, and log loss
  over all forecasts. Intervals resample whole lineages, since one draft appears at many dates.
- **Rules:** each change had a pass rule written before its result was seen.

## 7. Results

### 7.1 The test

![PR-AUC by draft state](figures/test-ranking.png)

16,865 forecasts, of which 2,058 became RFCs. The average beats the rule of thumb by 0.246 to 0.408
on individual drafts and 0.268 to 0.348 on adopted drafts (95% intervals).

What did not work:

- The revivable path model beats "expiry is final" on dormant drafts and not elsewhere, and a plain
  classifier ranks dormant drafts about as well.
- The average beats the plain classifier clearly only on individual drafts (+0.011 to +0.058).
- Forecasts ran high in every band.

![Calibration on the test](figures/test-calibration.png)

### 7.2 Later versions

![Log loss by version](figures/versions.png)

| Change | Log loss, 2015 to 2020 | 95% interval for the change |
|---|---|---|
| Version 1 | 0.1990 | |
| Add counts of mailing list discussion | 0.1956 | -0.0045 to -0.0022 |
| Add a language model reading it (version 2) | 0.1943 | -0.0018 to -0.0007 |
| Add other publication stream states | 0.1882 | -0.0077 to -0.0048 |
| Add the recent climate shift (version 3) | 0.1847 | -0.0044 to -0.0025 |

- **Counting beat reading.** A fine-tuned DistilBERT added about 40% as much as simple counts of
  messages and people, at far greater cost.
- **The largest gain was a data source**, not a model: stream states raised PR-AUC on individual
  drafts from 0.348 to 0.500. About 600 of 37,108 forecasts account for most of it.
- **The shift is the weakest claim.** It was negative on all eleven dates, so part of its gain may be
  a standing correction. A second correction, fitted on finished forecasts, failed.

### 7.3 Is the ensemble needed?

On version 3's design without the shift, all six models give 0.1882, removing any one gives 0.1880
to 0.1897, and the best single model gives 0.1918. Averaging helps, and most members are
interchangeable. This was measured after the design was fixed.

## 8. Live forecasting

Every Monday a scheduled job forecasts every live draft with each version's frozen model and commits
dated files that are never rewritten. Results are final 24 months after each date. This is the only
remaining fair comparison between versions.

## 9. Limits and responsible use

- A forecast describes association. It is not a judgement of a draft's technical quality, and a low
  number is not advice to abandon work.
- Author and group track records are inputs, so newcomers may be rated lower whatever their merit.
- Publishing a chance for an individual draft says something about its authors' work, and draft names
  often contain an author's name.
- The mail index holds no text, subjects or addresses, and senders are stored as keyed hashes. It is
  **pseudonymous, not anonymous**: each entry names a list and message number, so anyone can look the
  message up in the public archive and see who sent it.
- Draft links are undated and assumed known once both drafts exist, which may flatter past results.
- The data was downloaded in bulk without first consulting IETF operations staff, which current
  [guidance for researchers](https://datatracker.ietf.org/doc/draft-irtf-rasprg-analysing-ietf-data/)
  asks for. The weekly job reads only what is new.
- Some Datatracker history was filled in later and may be less reliable for early years.

## 10. Open questions

- Do versions 2 and 3 hold their advantage on forecasts made after December 2026?
- Is the gain from discussion mostly *who* takes part? Counts suggest so, but this was not isolated.
- Would a time-to-publication forecast be more useful than a 24-month probability? None is produced.
