# Data

Source: `https://datatracker.ietf.org/api/v1/doc/`, public and keyless. Pages are capped at 1,000
rows whatever limit is requested.

Counts on 2026-12-22:

| Table | Rows | Use |
|---|---|---|
| Drafts | 45,113 | name, title, abstract |
| New revision events | 310,175 | revision count, cadence, revivals |
| State change events | about 145,400 | IESG and working group stage |
| Expiry events | 32,530 | cross-check only, see trap 6 |
| RFC publication events | 9,885 | label |
| IESG approval events | 8,335 | stage |
| IESG process started events | 7,158 | stage |
| `became_rfc` links | 8,418 | joins drafts to their RFC |
| `replaces` links | 7,041 | joins renamed drafts |
| Draft authors | about 143,400 | author track record |

## Traps

1. `published_rfc` events belong to the RFC record, such as `rfc8576`, not to the draft. The label
   needs the `became_rfc` link. RFCs outnumber links, so some have no linked draft.
2. A draft adopted by a working group normally gets a new name and a new record, linked by
   `replaces`. Without that link the original looks abandoned when it succeeded.
3. Document fields hold today's values. Group, stream, area director, title, abstract, page count
   and author list may all differ from what was true at an earlier cutoff.
4. State changes also cover other document types, such as RFC status changes, so filter to drafts.
5. Explicit resurrection events are rare (82 `completed_resurrect`). Revivals have to be detected
   from revision dates.
6. Recorded expiry events are unreliable. There are only 31 to 367 a year in 2012 to 2015, against
   roughly 800 to 1,500 in most other years. Before about 2007 almost none belong to drafts that
   later returned, so using them would leak the outcome. Dormancy is defined by revision gaps.
7. Stored first versions (`dochistory`, revision 00) are complete only from April 2012. Earlier ones
   survive mostly for drafts that failed: 0.2% of the oldest snapshot rows with one became RFCs,
   against 24.5% without. They are used only for drafts first submitted from April 2012. Older drafts
   use today's author list, for author track records only.
8. Deleting later events and rebuilding does not catch traps 6 and 7, because the leak is in which
   records exist. Compare outcomes for rows with and without a field before using it.
