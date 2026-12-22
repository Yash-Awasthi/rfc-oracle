# Cleaning

The output is one row per draft per cutoff date, carrying the history of the drafts it replaced.
Drafts already replaced at the cutoff, or silent for more than two years, are left out.

1. Join drafts connected by `replaces` into a lineage. At each cutoff, use only members that
   already existed. Links carry no date, so treat a link as known from the first revision of the
   replacing draft. This is an approximation.
2. Handle merges and splits explicitly. Several drafts can be replaced by one, and one draft can be
   replaced by several. Do not let one RFC count as many independent successes.
3. Place cutoffs every six months, starting in 2004.
4. Assign each row a state at the cutoff: individual, adopted, IESG review or dormant. Drop
   lineages that are already RFCs. Keep dormant ones, because they can return.
5. Label the row with the state six months later, and with whether and when it became an RFC.
6. Mark outcomes that are not yet observable as censored, never as failures.

## IESG stage

The stage comes from dated IESG state changes, which are consistent from 2002. Working group
stages are dated too, but were recorded in useful numbers only from about 2013, so they are blank for
earlier cutoffs. They are on trial: they stay only if overall log loss in the backtest falls below
0.1998.

## Dormancy

A lineage is dormant once 185 days pass without a new revision, unless IESG processing has started.
Recorded expiry events are not used, as features or as labels.

## Leakage rule

A feature may use only events dated before the cutoff. A field that holds today's value is rebuilt
from history or left out. Titles and abstracts come from the current record, so text features stay
out of the main model until historical text is available, or are reported as a separate ablation.

## Features

Revision count and cadence, age, time since last revision, past expiries and revivals, current
state and time in it, adoption, name prefix, and author record (earlier drafts and earlier RFCs,
counted at the cutoff).
