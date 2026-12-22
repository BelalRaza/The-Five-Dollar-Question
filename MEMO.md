# Recommendation: replace "one claim per phone" with a risk score

**Project:** The $5 Question

**Decision needed:** approve a trial of the risk score for new-user and referral promos.

*This is a portfolio project. The data is simulated and the costs are assumptions, so the dollar amounts show the method rather than real savings.*

## Recommendation

Use the risk score instead of the one-claim-per-phone rule. Over a four-week test, both stopped 51% of promo abuse, but the score wrongly refused 80% fewer genuine customers.

| Weeks 9 to 12, 12,912 claims | One claim per phone | Risk score |
|---|---|---|
| Abuse stopped | 51% | 51% |
| Genuine customers refused, per 1,000 | 56 | 11 |
| Refusals without review that were right | 59% | 89% |
| Net saving against allowing everything | $746 | $3,356 |

The score saves $2,610 more (95% range: $2,183 to $3,067).

## Why it works better

A shared phone is often a family or a second-hand handset. The phone rule refuses them all. The score also looks at shared cards, group size, sign-up timing and whether linked accounts ever paid full price. It refuses outright only when the evidence is strong, and sends unclear cases to a person.

## How sure are we?

- The rules were locked before the test weeks were scored.
- The score had the higher saving under all nine cost scenarios. If a customer is worth $60 instead of $30, the phone rule loses $2,998.
- Most of the gain comes from the score itself. Without reviewers it still saves $3,027.

## What it does not solve

1. **A careful fraud ring got through.** It used a new phone for every account and paid cash. None of its 475 claims were stopped.
2. **Risk changes over time.** Claims scoring 3 to 4 were expected to be 38% abusive but were 22%, too low to be worth reviewing.
3. **More reviewers are not the answer.** Doubling reviews to 200 a week cut the saving to $3,193.

## Next steps

1. **Run it silently first.** Score live claims without acting on them, and compare the results with this test.
2. **Trial it on a random share of claims.** Measure how many refused customers really leave. That number drives the whole decision, and today it is a guess.
3. **Audit a random sample every week** and refresh the abuse probabilities.
4. **Investigate a driver signal.** The missed ring kept using the same few drivers and pickup areas. Check that any new rule does not flag genuine regular riders.
