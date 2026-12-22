"""Run the final test on weeks 9 to 12 and save it to data/results.duckdb.

Stops if the rules differ from rules.lock.json.

Run after run_sql.py: .venv/bin/python evaluate.py
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import duckdb

from lock_rules import LOCK, current_rules
from run_sql import DATA, ROOT, show

RESAMPLES = 2000
OURS, SIMPLE, SCORE_ONLY = "3. Our score", "2. One claim per phone", "4. Our score, no reviewers"


def saving_ranges(con):
    """Resample whole groups (rings, families) to see how much the saving could vary."""
    groups = defaultdict(lambda: defaultdict(float))
    for policy, key, net in con.execute("""
            SELECT policy, coalesce(group_name, 'claim_' || claim_id),
                   sum(CASE WHEN is_abusive THEN chance_refused * promo_usd
                            ELSE -chance_refused * refusal_usd END - review_usd)
            FROM outcomes WHERE scenario = 'base' GROUP BY ALL ORDER BY ALL""").fetchall():
        groups[key][policy] = net
    comparisons = {
        "Our score vs allow everything": lambda g: g[OURS],
        "Our score vs one claim per phone": lambda g: g[OURS] - g[SIMPLE],
        "Our score without reviewers vs one claim per phone": lambda g: g[SCORE_ONLY] - g[SIMPLE],
    }
    values = [tuple(f(g) for f in comparisons.values()) for g in groups.values()]
    rng = random.Random(7)
    totals = [tuple(map(sum, zip(*rng.choices(values, k=len(values))))) for _ in range(RESAMPLES)]
    for i, name in enumerate(comparisons):
        ordered = sorted(t[i] for t in totals)
        yield (name, sum(v[i] for v in values),
               ordered[int(0.025 * RESAMPLES)], ordered[int(0.975 * RESAMPLES)])


def main():
    if json.loads(LOCK.read_text()) != current_rules():
        sys.exit("The rules have changed since they were locked, so this test would not be fair.")
    out = DATA / "results.duckdb"
    out.unlink(missing_ok=True)
    with duckdb.connect(str(out)) as con:
        con.execute(f"ATTACH '{DATA / 'analysis.duckdb'}' AS a (READ_ONLY)")
        con.execute(f"ATTACH '{DATA / 'truth.duckdb'}' AS truth (READ_ONLY)")
        con.execute((ROOT / "sql" / "final" / "05_evaluation.sql").read_text())
        con.execute("CREATE TABLE saving_ranges (comparison VARCHAR, extra_saving_usd DOUBLE, low DOUBLE, high DOUBLE)")
        con.executemany("INSERT INTO saving_ranges VALUES (?, ?, ?, ?)", list(saving_ranges(con)))

        show(con, "Final test, weeks 9-12, base case",
             "SELECT * EXCLUDE (scenario) FROM policy_results WHERE scenario = 'base' ORDER BY policy")
        show(con, "Extra saving, with a 95% range from resampling the test claims", "FROM saving_ranges")
        show(con, "Share of claims refused, by who made them",
             """SELECT is_abusive, kind, max(claims) AS claims,
                       max(share_refused) FILTER (policy LIKE '2%') AS one_per_phone,
                       max(share_refused) FILTER (policy LIKE '3%') AS our_score,
                       max(share_refused) FILTER (policy LIKE '4%') AS score_no_reviewers
                FROM results_by_kind GROUP BY ALL ORDER BY is_abusive DESC, kind""")
        show(con, "New rings: claims paid before the first was withheld or reviewed",
             "SELECT * FROM ring_detection WHERE policy NOT LIKE '1%' ORDER BY kind, policy")
        show(con, "Chance of abuse: expected from weeks 1-8 and actual in weeks 9-12",
             "SELECT * FROM probability_check ORDER BY expected")
        show(con, "Net saving under each what-if",
             """SELECT scenario, max(net_saving_usd) FILTER (policy LIKE '2%') AS one_per_phone,
                       max(net_saving_usd) FILTER (policy LIKE '3%') AS our_score,
                       max(net_saving_usd) FILTER (policy LIKE '4%') AS score_no_reviewers,
                       arg_max(policy, net_saving_usd) AS best
                FROM policy_results GROUP BY scenario ORDER BY scenario""")


if __name__ == "__main__":
    main()
