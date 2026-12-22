# Model

A revivable multi-state hazard model in discrete time.

## States

| State | Can move to |
|---|---|
| Individual | adopted, IESG review, dormant, RFC |
| Adopted | IESG review, dormant, RFC |
| IESG review | adopted, dormant, RFC |
| Dormant | individual, adopted, IESG review, RFC |
| RFC | nothing; it is the only absorbing state |

Staying put is always possible. The table is a starting point, to be checked against the transition
counts in the data.

## Fitting

One gradient-boosted multiclass classifier estimates the probability of each next state six months
ahead, given the current state and features. Every observed six-month step is a training row.

## Forecasting

Each step has its own transition probabilities, conditional on features at the cutoff. Sum over all
state paths for four steps to get the 24-month probability, and go further for the median time. If the chance of publication never reaches one half, report that no median exists.

No future feature values have to be guessed. Drafts followed for only part of the 24 months still
contribute the steps that were observed.

## Layers

The forecast is the plain average, in log-odds, of six base models: two gradient-boosted classifiers,
two revivable path models (each pair with and without extra weight on recent years), the version with
final expiry, and a residual neural network that outputs the transition matrices.

## Comparisons

The simpler alternative treats expiry as final: a competing-risks model with RFC and expired both
absorbing. If the multi-state model does not beat it, the report says so.
