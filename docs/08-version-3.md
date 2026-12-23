# Version 3: other streams and calibration

Written before any result was seen.

## Questions

1. Does the state of a draft on the Independent Submission, IRTF or IAB stream improve the forecast?
2. Can the forecasts that run high be corrected using only what was known at the time?

## What prompted this

The 2022 to 2024 test showed forecasts running high. On past dates from 2013 to 2020, drafts that
had a state on one of the three other streams were given 21% on average and 49% became RFCs. The
ratio of forecast to actual rate on past dates also moved a lot, from 0.93 to 1.41, so no fixed
correction can work.

## Rules

- Versions 1 and 2 are frozen. Nothing here changes their models or files.
- The 2022 to 2024 test is not used to choose anything.
- Both changes are compared on the past dates used before, against version 2's design (log loss
  0.1943 on 2015 to 2020).
- A change stays only if overall log loss falls and the 95% interval for the change, resampling
  draft families, excludes zero.
- Stream states are judged first. Calibration is judged on top of whatever passed.
- If anything passes, version 3 is published weekly beside the others. The public record is the only
  fair comparison, because these dates have now been used to choose two designs.

## Stream states

Three added features, from state changes dated at or before the cutoff: which of the three streams,
how far along it the draft is, and days since it got there. They are recorded from 2013, so early
dates learn little from them.

## Calibration

Exactly two corrections are tried. Each adds one number to the log-odds of every forecast.

- **Outcomes so far:** the shift that would have calibrated the earlier forecasts whose 24 months had
  ended by the forecast date.
- **Recent climate:** the difference in log-odds between the share of drafts published within 12
  months in the newest group with a full 12 months, and the average of that share over earlier
  groups. This reacts a year sooner.

If both pass, the one with the lower log loss is kept. Trying two makes a lucky pass more likely, so
a pass that only just excludes zero is reported as weak.
