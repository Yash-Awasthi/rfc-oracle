# Evaluation

## Splits

A 24-month label is known only 24 months after its cutoff. Training must therefore stop early
enough that no training label uses information from after the first test cutoff.

| Split | Cutoffs for the 24-month label |
|---|---|
| Train | 2004 to January 2018 |
| Validate and calibrate | January 2020 |
| Test | January 2022 to July 2024 |

Six-month transition rows may run later, as long as each outcome is known before the split that
follows. The test set is used once, after all choices are fixed.

## Baselines

1. Base rate by current state.
2. The rule of thumb: name starts with `draft-ietf-` and at least three revisions.
3. A gradient-boosted classifier for the 24-month label.
4. The competing-risks model with expiry as final.

## Metrics

PR-AUC, Brier score, log loss, calibration table and precision in the top decile. Concordance for time
to RFC was planned but dropped before the test, because no median time is forecast yet. Confidence intervals resample whole lineages, since one draft appears at many cutoffs.

Report every metric separately for individual, adopted, IESG review and dormant drafts. Late-stage
drafts are easy to predict and would inflate a combined score.

## Is the multi-state model worth building?

Fixed on 2026-12-22, before revival rates were measured. Among lineages that became RFCs, find the
share that went dormant at least once first. At 5% or more, build the multi-state model. Below
that, use the simpler competing-risks model and report the revival rate as the reason.

Result: build it. The first measurement, from expiry events, gave 19.3%. Those events proved biased,
so the definition changed to revision gaps after that result was seen. The 5% threshold did not
change, and both definitions pass it. Of 8,383 lineages that became RFCs, before IESG review:

| Dormant for at least | Share, revision gaps |
|---|---|
| Any time | 45.4% |
| 30 days | 35.5% |
| 90 days | 21.4% |
| 180 days | 13.2% |

Many lapses are short, and six-month snapshots will miss some of them. This shows that revival is
common, not that modelling it improves forecasts. Only the comparison with competing risks can.

Run `uv run python -m rfc_oracle.revivals` to reproduce the table.

## Pass criteria

The model must beat the rule of thumb on both individual and adopted drafts in the test set, with
confidence intervals on the difference that exclude zero. Otherwise publish it as a negative result.

## Validation results, January 2020

PR-AUC for publication within 24 months, trained on cutoffs up to January 2018. The test cutoffs
have not been used.

| Group | Rows | RFCs | Rule of thumb | Prefix and revision band | Gradient boosting |
|---|---|---|---|---|---|
| Individual | 1,076 | 45 | 0.042 | 0.065 | 0.234 |
| Adopted | 513 | 119 | 0.238 | 0.271 | 0.397 |
| IESG review | 309 | 245 | 0.810 | 0.819 | 0.917 |
| Dormant | 1,139 | 7 | 0.011 | 0.017 | 0.053 |

The 95% intervals for the gain over both rules exclude zero in every group. Seven dormant successes
are too few to conclude much.

Forecasts are too high. Adopted drafts were given 40% on average and 23% were published; individual
drafts were given 8% and 4% were published. Calibration has to be fixed before the tool is useful.
This is one validation date, so results may differ in other periods.

## Backtest, January 2015 to January 2020

Eleven past dates, each forecast using only outcomes known at the time. PR-AUC is averaged over
dates; log loss is over all 37,108 forecasts. The test cutoffs have still not been used.

| Model | Individual | Adopted | IESG review | Dormant | Log loss |
|---|---|---|---|---|---|
| Prefix and revision band | 0.080 | 0.377 | 0.774 | 0.052 | |
| Classifier, recent years weighted | 0.310 | 0.490 | 0.902 | 0.143 | 0.2049 |
| Expiry final | 0.313 | 0.520 | 0.916 | 0.010 | 0.2098 |
| Revivable path, recent years weighted | 0.317 | 0.517 | 0.918 | 0.162 | 0.2032 |
| Neural path | 0.261 | 0.481 | 0.903 | 0.114 | |
| Average of six | 0.325 | 0.518 | 0.922 | 0.149 | 0.1998 |

- The revivable model beats final expiry only on dormant drafts, which the latter cannot rank at all.
  On live drafts the difference in log loss is not distinguishable from zero.
- Removing the path models from the average raises log loss by 0.0019 (95% interval 0.0011 to
  0.0028). Removing the neural model raises it by 0.0011 (0.0006 to 0.0016), although it is the
  weakest learned model alone on live drafts.
- A learned combiner with calibration by state did worse than the plain average on adopted drafts
  (log loss 0.609 against 0.597), so it is not used. Forecasts for adopted drafts are still too high:
  40% on average, against 33% published.
- These dates were used to choose the design, so expect somewhat lower scores on the test set.

## Working group stage features

They were to stay if overall backtest log loss fell below 0.1998. It fell to 0.1990, so they stay.
The 95% interval for the change is -0.0019 to +0.0001, so the overall gain is not certain.

| Group | Log loss before | After | 95% interval for the change |
|---|---|---|---|
| Individual | 0.1609 | 0.1602 | -0.0013 to 0.0000 |
| Adopted | 0.5975 | 0.5884 | -0.0144 to -0.0035 |
| IESG review | 0.4787 | 0.4942 | +0.0095 to +0.0211 |
| Dormant | 0.0440 | 0.0434 | -0.0009 to -0.0003 |

They help adopted drafts and hurt drafts in IESG review. Overconfidence on adopted drafts is not
fixed: in January 2020 the average forecast was 36% and 23% were published.

## Frozen design for the final test

Written before the test was run.

- Forecast: plain average, in log-odds, of the six base models, with the current features.
- All models are fitted once, on outcomes known by 2022-01-01, and applied to the six cutoffs from
  January 2022 to July 2024.
- Pass: the average beats the rule of thumb on PR-AUC for individual drafts and for adopted drafts,
  with 95% intervals that exclude zero, resampling whole lineages.
- Expected weakness: forecasts for adopted drafts will probably be too high.
- Nothing is changed in response to the result. Any later version is judged on new data.

## Final test, January 2022 to July 2024

Run once, after the design was frozen in commit 6a0caef. **Passed.** 16,865 forecasts, 2,058 of which
became RFCs within 24 months. PR-AUC averaged over the six cutoffs:

| Model | Individual | Adopted | IESG review | Dormant | Log loss, all |
|---|---|---|---|---|---|
| Rule of thumb | 0.033 | 0.239 | 0.797 | 0.038 | 0.299 |
| Prefix and revision band | 0.043 | 0.244 | 0.782 | 0.069 | 0.301 |
| Classifier | 0.338 | 0.539 | 0.911 | 0.193 | 0.189 |
| Classifier, recent years weighted | 0.355 | 0.538 | 0.906 | 0.214 | 0.186 |
| Expiry final | 0.381 | 0.534 | 0.909 | 0.013 | 0.197 |
| Revivable path | 0.375 | 0.535 | 0.910 | 0.195 | 0.194 |
| Revivable path, recent years weighted | 0.357 | 0.534 | 0.908 | 0.183 | 0.192 |
| Neural path | 0.327 | 0.483 | 0.860 | 0.152 | 0.200 |
| **Average of six** | 0.378 | 0.547 | 0.909 | 0.209 | 0.186 |

Gain of the average over the rule of thumb, 95% interval: individual +0.246 to +0.408, adopted +0.268
to +0.348.

What did not work as hoped:

- The revivable path model beats final expiry on dormant drafts (+0.086 to +0.239) and not on
  individual, adopted or IESG drafts. A plain classifier ranks dormant drafts about as well, so the
  path model is not needed for that.
- The average beats the plain classifier clearly only on individual drafts (+0.011 to +0.058).
- Forecasts are too high in every band. Live drafts given 20% to 30% were published 18% of the time;
  those given 0% to 10%, 1% of the time. Adopted drafts were given 30% on average and 23% were
  published.
