# rfc-oracle explained

A plain-language guide to every part of the project.

## The problem

Internet standards are published as RFCs. Each one starts as an Internet-Draft, a proposal anyone
can submit. Most drafts never become RFCs. Someone deciding whether to build on a draft wants to know
its chances now, not in two years.

A draft can be:

- **Individual:** submitted by its authors, with no group behind it.
- **Adopted:** taken on by an IETF working group.
- **In IESG review:** at the final approval stage.
- **Dormant:** untouched for 185 days, which is when drafts expire.
- **RFC:** published. This is the only state a draft cannot leave.

## The data

The IETF publishes a dated log of what happens to each draft. Twice a year from 2004, the project
asks: what was known about every live draft on this day, and what happened next? Each answer is one
training row, about 153,000 in all.

## Leaks, the main danger

A leak is information in the training data that would not have been available at the time. It makes a
model look excellent in testing and fail in real use. Two were found here:

1. **Expiry records.** Before about 2007, expiry events survive almost only for drafts that never
   came back. A model could learn "has an expiry record, so it failed". The project uses gaps between
   revisions instead.
2. **First-version records.** Before April 2012, a stored first version almost guaranteed failure:
   0.2% of the oldest rows with one became RFCs, against 24.5% without. These fields are blank for
   older drafts.

The project also deletes everything after a date, rebuilds the features, and checks nothing changed.
That test did not catch either leak above, because the clue was which records exist, not their dates.
Comparing success rates with and without each field did.

## The models

**Classifier.** Many small decision trees, each correcting the ones before, answer one question: will
this draft be an RFC within 24 months?

**Path model.** Instead of jumping to the answer, it predicts each six-month step: from adopted, what
is the chance of moving to review, going dormant, staying put or being published? Adding up every
possible route over four steps gives the 24-month chance. Dormant drafts can come back, which a
standard model with expiry as the end cannot represent.

**Neural path model.** The same idea, with a neural network producing the step probabilities.

**Version 2.** The same models, given two more kinds of clue from the mailing lists: how much people
are discussing a draft, and what a small language model makes of what they say. Counting helped more
than reading. It is published next to version 1, so real outcomes can show which is better.

**Version 3.** Some drafts are published by routes outside the usual working groups, and the earlier
versions could not see those. Version 3 can. It also lowers its forecasts a little, because a smaller
share of drafts has been published lately.

**Average.** The final forecast averages six models. They make different mistakes, so the average
had the lowest overall error, although the plain classifier came very close.

## How it is judged

The model is replayed on past dates and may only learn from outcomes known by then. The years 2022 to
2024 are kept aside and used once, at the end. Checking them repeatedly while making changes would
slowly tune the project to them.

- **PR-AUC:** whether real successes are ranked near the top. Compare it with the share that succeed:
  if 5% become RFCs, random guessing scores about 0.05.
- **Log loss:** whether the probabilities are right, with confident mistakes punished most. Lower is
  better.
- **Calibration:** of drafts given a 40% chance, about 40% should be published.

## What can be claimed

- The models beat the usual rule of thumb by a wide margin.
- They passed a final test on 2022 to 2024 that was run once, after the design was fixed.
- The path model is clearly better than final expiry on dormant drafts only. On live drafts the two
  are too close to separate. A plain classifier also ranks dormant drafts well.
- Forecasts run somewhat high, because fewer drafts are published now than in the training years.
- Multi-state models already exist in medical statistics. Applying one to standards is an adaptation,
  not an invention.

## Questions to be ready for

- Why not a random train and test split? The same draft appears at many dates, so a random split
  would put its future in the training data.
- Why not accuracy? Predicting "never" for individual drafts would be about 95% accurate and useless.
- Why keep the neural network if it is weaker alone? Removing it makes the average measurably worse.
- Why was the learned combiner dropped? It did worse than a plain average on adopted drafts.
