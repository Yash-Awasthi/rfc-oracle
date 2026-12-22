# Version 2: mailing list discussion

Written before any mailing list result was seen.

## Question

Does what people say about a draft on its working group list improve the forecast, beyond what its
revision history, stage, authors and group already show?

## Data

The IETF mailing list archive, read anonymously over IMAP. Headers come first, then message text only
for discussions tied to a draft. Senders are stored as hashes, and no messages are republished.

A message belongs to a draft if the subject names it, or if it replies to one that does. Only messages
received before a cutoff may be used at that cutoff. The archive's received time is checked against
the sender's date, because either can be wrong.

## Steps

1. **Counts.** Messages, distinct people, reply depth and time since last discussion.
2. **Language model.** A small pretrained model fine-tuned to read messages about a draft and
   recognise support, objection and unresolved issues, by predicting what happened next.
3. **Combination.** Add either to the current average only if it passes the rule below.

## A new kind of leak

A pretrained language model may already know which drafts became RFCs, because it has read about them.
Two protections:

- Use a model whose training text ends before the backtest dates being scored, and report which dates
  that allows.
- Replace draft names, RFC numbers and working group names with placeholders in its input.

## Rules

- The 2022 to 2024 test has been used and is not used to choose anything here.
- Compare on past dates up to January 2020, as for version 1.
- Counts stay only if overall log loss falls and the 95% interval for the change excludes zero.
- The language model stays only if it does the same on top of the counts. It costs far more to run,
  so matching the counts is not enough.
- If a version 2 passes, it is published every week beside version 1, not in place of it. The public
  record decides which is better.

## Result: discussion counts pass

2,166,088 messages from 555 lists, of which 637,969 human messages link to 24,840 draft names.
Eleven past dates, 37,108 forecasts, six-model average with and without the counts:

| Group | Log loss before | After | 95% interval for the change | PR-AUC before | After |
|---|---|---|---|---|---|
| All | 0.1990 | 0.1956 | -0.0045 to -0.0022 | | |
| Individual | 0.1602 | 0.1577 | -0.0037 to -0.0015 | 0.328 | 0.339 |
| Adopted | 0.5884 | 0.5742 | -0.0205 to -0.0075 | 0.552 | 0.571 |
| IESG review | 0.4942 | 0.4923 | -0.0057 to +0.0019 | 0.922 | 0.922 |
| Dormant | 0.0434 | 0.0430 | -0.0008 to 0.0000 | 0.159 | 0.179 |

The counts stay. They help individual and adopted drafts most, and make no clear difference in IESG
review. The language model now has to improve on 0.1956.

Reproduce with `rfc_oracle.mail`, `rfc_oracle.discussion`, `rfc_oracle.backtest --discussion` and
`rfc_oracle.compare`.

## Language model design

Written before its result was known.

- **Model:** `distilbert-base-uncased`, distilled from a model released in October 2018.
- **Input:** the draft's state and up to eight of its latest human messages from the past year, newest
  first, cut to 384 tokens. Draft names, RFC numbers, and the draft's own group and list names are
  replaced. The topic is still visible, so a well-known draft might be recognisable.
- **Training:** one copy per January from 2010 to 2020. Each learns only from outcomes known at its
  date, predicting the draft's state 6, 12, 18 and 24 months ahead, and scores drafts for the next
  year.
- **Use:** its scores become extra features for the six models, on top of the discussion counts.
- **Judging:** the rule above, on the same eleven dates, against a log loss of 0.1956. The dates from
  January 2019 are also reported alone, because the pretrained model cannot have read about later
  outcomes. If the gain appears only before 2019, treat it as a leak.
