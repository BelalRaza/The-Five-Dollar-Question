# Promo Abuse: who should lose the discount?

**Status:** all five steps are built. The rules were locked in `rules.lock.json` before the final test, and section 9 has the results. All data is simulated, and every dollar value is an assumption.

## 1. The question

A ride-hailing company gives new customers $5 off their first ride and pays $5 for each referral. Some people open many accounts to claim these again and again.

> Which promo claims should we allow, withhold or review, how much does that save, and how many genuine customers do we wrongly refuse?

**Decision unit:** one promo claim, decided at the moment it is made.
**Not included:** banning accounts, stolen cards, GPS spoofing. Bans cost more when wrong and need their own analysis.

## 2. The money

| Assumption | Base | Range to test |
|---|---|---|
| Loss when an abusive claim is paid | $5 | fixed by the promo |
| Value of a new genuine customer | $30 | $15 to $60 |
| Extra chance they leave if refused | 20% | 20% |
| **Net cost of refusing a genuine customer** | **$6** | **$3 to $12** |
| Cost of one manual review | $1 | $0.50 to $2 |
| Reviewer is correct | 90% | 80% to 95% |
| Review capacity | 100 a week | 50 to 200 |

If `p` is the chance that a claim is abusive, the expected cost of each action is:

- Allow: `5p`
- Withhold: `6(1 - p)`
- Review: `1 + 10% x 5p + 10% x 6(1 - p)` = `1.6 - 0.1p`

Choosing the cheapest action gives three zones:

| Chance of abuse | Action |
|---|---|
| Below about 31% | Allow |
| About 31% to 75% | Review |
| Above about 75% | Withhold |

Without a review team, the single cut-off is about 55%. It moves from 38% to 71% as the cost of a wrong refusal goes from $3 to $12.

There are more review cases than capacity, so claims that need a person are held until the end of the day. That day's share of the 100 weekly slots goes to the claims where a review saves the most. The rest use the 55% cut-off. Ranking over a whole week would mean using claims that haven't happened yet.

## 3. The simulated world

The service launches in a new market, and we follow its first twelve weeks: 39,992 genuine accounts, 3,287 fake ones and 39,609 promo claims, of which 9.3% are abusive. Pattern D, added after the lock, brings 477 more fake accounts and 475 more abusive claims, all in weeks 9 to 12.

A solo repeater's or self-referrer's own first account is genuine, because that person is entitled to one discount. Only the extra accounts and their claims count as abuse.

**Abusers**

| Pattern | Behaviour | Main clue |
|---|---|---|
| A. Solo repeater | 2 to 5 accounts, one phone | Shared device or card |
| B. Device farm | 20 to 200 accounts on a few phones | Large group, sign-up bursts |
| C. Self-referrer | Refers their own fake accounts | Referrer and new user share a device |
| D. Careful ring | New device per account, pays cash, uses the same few drivers | **No device or card link** |

Pattern D appears only in weeks 9 to 12 and is added after the rules are frozen. We expect to miss much of it, and will report how much.

**Genuine customers who look suspicious**

- Families sharing a phone or card, who often invite each other
- Second-hand phones with a previous owner's account
- Offices and universities sharing one Wi-Fi address
- A popular student who refers 25 real friends
- Tourists who take one ride and never return

Without these people, the problem would be unrealistically easy.

## 4. Tables

| Table | One row per | Key columns |
|---|---|---|
| `users` | account | `user_id`, `signup_at`, `city` |
| `logins` | login | `user_id`, `device_id`, `ip_address`, `login_at` |
| `user_cards` | card added | `user_id`, `card_id`, `added_at` |
| `promos` | promotion | `promo_id`, `type`, `value_usd` |
| `promo_claims` | claim | `claim_id`, `user_id`, `promo_id`, `referred_id` (referral claims only), `claimed_at` |
| `referrals` | referral | `referrer_id`, `referred_id`, `referred_at` |
| `rides` | ride | `ride_id`, `user_id`, `driver_id`, `pickup_area`, `requested_at`, `fare_usd`, `discount_usd`, `payment_type` |
| `audits` | audited claim | `claim_id`, `audited_at`, `outcome` |
| `assumptions` | cost setting | `name`, `base`, `low`, `high` |

**Hidden answers:** the true labels live in a separate `truth.duckdb`. Detection SQL never connects to it; only the final scoring step does.

**What the analyst can learn from:** `audits` holds the outcome of a random 10% of claims from weeks 1 to 8. A random sample matters because checking only suspicious claims would give a distorted picture of abuse. Audits are in-depth checks and assumed to be always right, unlike the quick $1 reviews in section 2. Rules may only use audits finished before week 9 starts.

## 5. Detection signals

| Signal | Strength | Who it could wrongly hit |
|---|---|---|
| Other accounts on this device already claimed this promo | Strong at 3+, weak at 1 | Families, second-hand phones |
| Other accounts on this card already claimed it | Medium | Parents paying for children |
| Size of the device and card group | Strong when large | Large households |
| 3+ sign-ups on one device in 24 hours | Strong | Rare |
| Referrer and new user share a device or card | Strong | Family referrals |
| Most older linked accounts never paid full price | Medium | Tourists |
| Claimed within 10 minutes of sign-up | Weak | Keen new customers |
| Shared Wi-Fi address | Supporting only, earns no points | Offices, universities |

**From signals to a probability:** add the signals into a score, split it into bands, then use the audited claims to measure the abuse rate in each band. That rate is `p` in section 2. Merge bands that have too few audited claims.

| Score | Audited claims | Chance of abuse | Cheapest action |
|---|---|---|---|
| 0 | 1,418 | 1% | Allow |
| 1 | 784 | 4% | Allow |
| 2 | 50 | 25% | Allow |
| 3-4 | 121 | 38% | Review, otherwise allow |
| 5-6 | 56 | 55.2% | Review, otherwise withhold |
| 7+ | 98 | 94% | Withhold |

The fallback for scores 5-6 is almost a coin toss: 55.2% against a cut-off of 54.5%, from only 56 claims.

**Two traps to avoid**

1. **Seeing the future.** Each signal uses only events before `claimed_at`. Groups are rebuilt daily from data up to the previous day; same-day activity is checked directly by device and card.
2. **One giant group.** Wi-Fi addresses never link accounts, since one office could join hundreds of strangers.

## 6. Fair test

- **Weeks 1 to 8:** build signals, set points and measure `p`.
- **Freeze:** lock the rules with `lock_rules.py` before generating pattern D.
- **Weeks 9 to 12:** score once, with no more tuning.

Compare these policies:

1. Allow every claim
2. Simple rule: one claim per device
3. Our scoring policy
4. Our score without reviewers, to separate the value of the score from the value of the reviewers. Added after the lock but before seeing any test results.

**Net saving** = abuse stopped - cost of genuine customers refused - review cost, compared with allowing everything.

The project succeeds if it gives a trustworthy answer, even if the simple rule wins. In that case, we recommend the simple rule.

**Also report**

- Abuse loss rate: abusive promo dollars / all promo dollars
- Share of withheld claims that were truly abusive
- Share of abuse caught, split by pattern A to D
- Genuine customers refused per 1,000, split by lookalike type
- Claims a ring makes before it is first caught
- Whether the winning policy changes across the ranges in section 2

## 7. What gets built

```
data/            generated databases (not committed)
data_generator/   Python: creates the simulated world
sql/01_staging    clean tables and data checks
sql/02_groups     linked accounts (recursive SQL)
sql/03_signals    signals as known at claim time
sql/03b_signal_quality  how often each signal is right (audited claims only)
sql/04_decisions  score, probability, action
sql/04b_training_check  early cost check on audited claims
sql/final/05_evaluation  money, errors, sensitivity (uses the hidden answers)
tests/            leakage and data-quality checks
run_sql.py        runs the SQL files in order
evaluate.py       runs the final test, only if the rules are still locked
lock_rules.py     locks the rules and detects later changes
dashboard/        web dashboard, plus CSV files for Tableau
MEMO.md           one-page recommendation
README.md         summary, method, limits
```

**Tools:** DuckDB for SQL (free, no server), Python for generating data only, and one HTML page for the dashboard (opens anywhere, no account needed). The same results are exported as CSV files for a Tableau version.

**Build order**

1. Data generator and checks
2. Signals and account groups
3. Scores, decisions and freeze
4. Pattern D, final test and sensitivity
5. Dashboard, memo and README

**Run it**

```bash
.venv/bin/python data_generator/generate.py
.venv/bin/python tests/check_data.py
.venv/bin/python run_sql.py
.venv/bin/python tests/check_signals.py
.venv/bin/python tests/check_decisions.py
.venv/bin/python lock_rules.py --check
.venv/bin/python evaluate.py
.venv/bin/python tests/check_evaluation.py
.venv/bin/python dashboard/build.py
```

## 8. Limits to state openly

- Simulated results show the method, not real savings.
- The same project creates the abuse and detects it. Hidden labels and pattern D reduce this bias but don't remove it.
- The costs are assumptions. A real company would measure the effect of refusing customers with a controlled experiment.
- No genuine group in this world is very large, so groups of 10+ look like perfect evidence of abuse. In reality, a company card shared by staff could look the same.
- Real abusers adapt once rules go live.

## 9. Final test results (weeks 9 to 12)

12,912 claims, 13.6% abusive. Base-case costs.

| Policy | Abuse stopped | Genuine customers refused per 1,000 | Net saving |
|---|---|---|---|
| Allow everything | 0% | 0 | $0 |
| One claim per phone | 51% | 56 | $746 |
| **Our score** | **51%** | **11** | **$3,356** |
| Our score, no reviewers | 51% | 21 | $3,027 |

Our score saves $2,610 more than the simple rule (95% range from resampling: $2,183 to $3,067). It stops the same amount of abuse; the gain comes from refusing far fewer genuine customers. It has the highest saving in all 9 scenarios. If a customer is worth $60, the simple rule loses $2,998.

**What went wrong**

- **Pattern D was missed completely:** 0 of 475 claims were withheld or reviewed. Without it, our score stops 71% of abuse.
- **Risk drifted.** Scores 3-4 were expected to be 38% abusive but were 22%, below the 31% needed to justify a review. Scores 5-6 were expected to be 55% but were 45%, so withholding was the wrong fallback.
- **More reviewers did not help.** Doubling to 200 a week cut the saving from $3,356 to $3,193, because the extra reviews went to those scores 3-4.
- **The simple rule reacts faster to new device farms:** a median of 2 claims paid before the first action, against 4 for our score.

**What to do next in a real company** (not applied here, because the test weeks are now used up)

- Keep auditing a random sample every week and refresh the probabilities.
- Test new signals for pattern D, such as many first rides with the same driver from the same pickup area.
