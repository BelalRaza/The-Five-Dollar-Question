# The $5 Question: who should lose the discount?

A ride-hailing company gives new customers $5 off and pays $5 per referral. Some people open many accounts to claim again and again. This project decides which claims to **allow, withhold or review**, and measures whether refusing them is worth the money.

**Result:** in a locked test on later weeks, my risk score stopped as much abuse as a one-claim-per-phone rule (51%) while wrongly refusing **80% fewer genuine customers**. Net saving was $3,356, against $746 for the simple rule.

**All data is simulated and all costs are assumptions.** The project shows the method, not real savings.

[![Dashboard showing the final test results](dashboard/preview.png)](https://belalraza.github.io/The-Five-Dollar-Question-/dashboard/)

- **[Recommendation memo](MEMO.md):** the one-page version for a manager
- **[Live dashboard](https://belalraza.github.io/The-Five-Dollar-Question-/dashboard/):** charts with hover details and tables
- **[Design and full results](DESIGN.md):** assumptions, data model, limits

## How it works

1. **Simulate** 12 weeks of rides, with four kinds of abuse and genuine customers who look suspicious, such as families sharing a phone.
2. **Link accounts** that share phones or cards, using recursive SQL ([02_groups.sql](sql/02_groups.sql)).
3. **Build signals** using only what was known when each claim was made ([03_signals.sql](sql/03_signals.sql)).
4. **Score and decide.** A random 10% audit turns scores into a chance of abuse, and each claim gets the cheapest action ([04_decisions.sql](sql/04_decisions.sql)).
5. **Lock the rules,** then test them on weeks 9 to 12 ([05_evaluation.sql](sql/final/05_evaluation.sql)).

## What I learned

- **Fewer wrong refusals created the value,** not more abuse caught.
- **The score missed one fraud ring completely.** I added it after locking the rules to find out what they could not see: 0 of its 475 claims were stopped.
- **Doubling the reviewers lowered the saving,** because the extra reviews went to claims that had become less risky.

## Keeping the test honest

- True labels sit in a separate database that the detection SQL never opens.
- Deleting all data after a chosen date and rebuilding leaves every earlier signal unchanged.
- The final test refuses to run if the rules differ from `rules.lock.json`.
- Account groups, decisions and savings are each recalculated in Python and compared with the SQL.

## Run it

Needs Python 3. Tested with Python 3.14 and DuckDB 2.0.1.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

.venv/bin/python data_generator/generate.py
.venv/bin/python run_sql.py
.venv/bin/python evaluate.py
.venv/bin/python dashboard/build.py
```

Checks:

```bash
.venv/bin/python tests/check_data.py
.venv/bin/python tests/check_signals.py
.venv/bin/python tests/check_decisions.py
.venv/bin/python tests/check_evaluation.py
```

**Tools:** SQL (DuckDB), Python, HTML. `dashboard/tableau_data/` has CSV files ready for Tableau.
