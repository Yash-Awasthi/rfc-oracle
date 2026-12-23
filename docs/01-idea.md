# Idea

In one line: most internet standards proposals die, and this model forecasts which ones survive,
when, and which dead ones come back.

## Who it helps

- Protocol engineers deciding whether to build against a draft now or wait.
- Area directors, working group chairs and sponsoring companies deciding where to spend effort.

For a given draft the tool returns the probability of becoming an RFC within 24 months and the main
factors behind it. A median time to publication and a risk of going dormant were planned and are not
produced.

## Related work

A short search found no project that forecasts draft-to-RFC publication and its timing. That is
not proof that none exists. The descriptions below come from search excerpts, so read the papers
before citing them.

- [The Web We Weave](https://sodestream.github.io/publications/web-we-weave-icwsm.pdf): logistic
  regression on 11,632 drafts, predicting working group adoption.
- [Characterising the IETF Through the Lens of RFC Deployment](https://sodestream.github.io/publications/characterising-ietf-rfc-deployment.pdf):
  predicts the success of RFCs after publication.
- [ietf-dissertation](https://github.com/haozhezhangcs-droid/ietf-dissertation): studies
  organisational participation and draft outcomes, and claims associations only.
- [rfc-obsolescence-survival](https://github.com/munimtechnologies/rfc-obsolescence-survival):
  survival analysis of how long published RFCs last before being made obsolete.

## What is new

The application, and the treatment of expiry as a state a draft can leave. Multi-state models are
established in medical statistics, so the claim is an adaptation, not a new class of algorithm.
