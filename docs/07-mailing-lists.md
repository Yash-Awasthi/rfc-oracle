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

## Result: the language model passes, by a small margin

Six-model average with discussion counts, with and without the language model's scores:

| Group | Log loss before | After | 95% interval for the change | PR-AUC before | After |
|---|---|---|---|---|---|
| All, 2015 to 2020 | 0.1956 | 0.1943 | -0.0018 to -0.0007 | | |
| Individual | 0.1577 | 0.1560 | -0.0026 to -0.0008 | 0.339 | 0.348 |
| Adopted | 0.5742 | 0.5700 | -0.0066 to -0.0019 | 0.571 | 0.577 |
| IESG review | 0.4923 | 0.4925 | -0.0029 to +0.0031 | 0.922 | 0.922 |
| Dormant | 0.0430 | 0.0429 | -0.0003 to +0.0002 | 0.179 | 0.178 |
| All, from January 2019 | 0.2092 | 0.2080 | -0.0023 to 0.0000 | | |

- The gain is about the same size from 2019, when the pretrained model cannot have read about
  outcomes, so it does not look like a leak. With three dates, that check only just excludes zero.
- From 2019 the gain is on adopted drafts only. For individual drafts the earlier gain disappears.
- It is about 40% of the gain from simple counts, at far greater cost. Counting who is talking matters
  more than reading what they say, at least for a model of this size.
- 41% of forecasts had discussion in the past year for it to read.

Together, version 2 takes log loss on these dates from 0.1990 to 0.1943. These dates were used to
choose the design, so the fair comparison with version 1 is the weekly public record.

## Weekly use

Version 2 was fitted on outcomes known by 22 December 2026 and then frozen. Each week, after version 1
is published, a second step forecasts the same drafts as of the same moment:

1. It continues a compact index of the archive, reading only messages that arrived since the last
   run. The updated index is kept in the job's cache; if that is lost, it starts again from the
   released one. The index says which message concerns which draft, when, and in which thread. It has no
   subjects, text or addresses. Senders are hashed with a secret key. The index is pseudonymous,
   not anonymous: it names each message's list and number, so the sender can be looked up in the
   public archive.
2. It fetches the recent messages about live drafts, scores them, and discards the text.
3. It writes `site/forecasts_v2`, never touching version 1's files. If more than 2% of the messages
   cannot be read, or the two versions cover different drafts, it publishes nothing that week.

For July 2026 the live code gave the same discussion counts as the training data for all 4,429
drafts, and the same text for 1,523 of the 1,532 with discussion. The rest differed only in the order
of messages sent in the same second.

One gap was found and fixed before fitting: drafts from July 2020 had no language model scores,
because that year's copy ran before later rows were prepared. No backtest result used those rows.

To rebuild it, set `RFC_ORACLE_SENDER_KEY` to a random secret of at least 32 characters, then:

    uv sync --extra reader
    uv run python -m rfc_oracle.mail
    uv run python -m rfc_oracle.mail_text --first 2008-01
    uv run python -m rfc_oracle.discussion
    uv run python -m rfc_oracle.reader_inputs --last 2026-07
    uv run scripts/train_reader.py 2010-01 2011-01    # and each January to 2026-01
    uv run scripts/train_reader.py 2026-12 --save models/reader
    uv run python -m rfc_oracle.train --discussion data/discussion.parquet --reader data/reader --out models/forecaster_v2.joblib
    uv run python -m rfc_oracle.mail_index

The language model steps need an NVIDIA GPU.
