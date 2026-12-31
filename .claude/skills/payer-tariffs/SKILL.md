---
name: payer-tariffs
description: Compare provider and payer price lists, prepare counteroffers and tier payers or corporate clients. Use for HMO, insurer or corporate tariff work.
---
# Payer tariffs

Figures come from code, never from reading. Use the user's tariff comparison skill if it is available, otherwise pandas.

1. LOAD both lists. Count rows in and rows used. Report what was dropped and why.
2. MATCH services: by code, then exact name, then close name. Close matches go in a list with a score for a person to confirm. Never merge two different services to raise the match rate.
3. COMPARE per matched service: ours, theirs, gap in money and per cent. Weight by expected volume if volumes exist. If they do not, say the average is unweighted.
4. POSITION by category: accept, counter, hold. A floor price comes only from Finance. Without it, the category is `[MISSING: floor price, from Finance]` and no counter is proposed.
5. REPLY through `correspondence`. The internal sheet and the letter are separate files, so a floor can never travel with an attachment.
6. TIERING: score every organisation on the same stated criteria, each score with its source. Unknown is not zero.

Bar: totals recalculate; every unmatched service listed; the external file holds no internal figure.
