"""Build dashboard/index.html and the Tableau files from data/results.duckdb.

Run after evaluate.py: .venv/bin/python dashboard/build.py
"""
import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"

QUERIES = {
    "policies": "SELECT * EXCLUDE (scenario) FROM policy_results WHERE scenario = 'base' ORDER BY net_saving_usd DESC",
    "ranges": "SELECT comparison, extra_saving_usd AS extra, low, high FROM saving_ranges",
    "kinds": """SELECT is_abusive, kind, max(claims) AS claims,
                       max(share_refused) FILTER (policy LIKE '2.%') AS simple,
                       max(share_refused) FILTER (policy LIKE '3.%') AS ours
                FROM results_by_kind GROUP BY ALL ORDER BY ALL""",
    "scenarios": """SELECT scenario, max(net_saving_usd) FILTER (policy LIKE '2.%') AS simple,
                           max(net_saving_usd) FILTER (policy LIKE '3.%') AS ours
                    FROM policy_results GROUP BY scenario ORDER BY scenario""",
    "bands": "SELECT score_range, expected, actual, claims FROM probability_check ORDER BY expected",
}
TABLEAU = {
    "policy_results": "SELECT * FROM policy_results ORDER BY ALL",
    "results_by_group": "SELECT * FROM results_by_kind ORDER BY ALL",
    "risk_by_score": "SELECT * FROM probability_check ORDER BY expected",
    "claims_base_case": """SELECT policy, claim_id, promo_id, claimed_at, kind, is_abusive, action, chance_refused
                           FROM outcomes WHERE scenario = 'base' ORDER BY policy, claim_id""",
}


def main():
    with duckdb.connect(str(DATA / "results.duckdb"), read_only=True) as con:
        def records(sql):
            result = con.execute(sql)
            names = [d[0] for d in result.description]
            return [dict(zip(names, row)) for row in result.fetchall()]

        data = {name: records(sql) for name, sql in QUERIES.items()}
        out = HERE / "tableau_data"
        out.mkdir(exist_ok=True)
        for name, sql in TABLEAU.items():
            con.sql(sql).write_csv(str(out / f"{name}.csv"))

    # The two cut-offs from DESIGN.md section 2, worked out from the base costs.
    with duckdb.connect(str(DATA / "analysis.duckdb"), read_only=True) as con:
        promo, refusal, review, error = con.execute(
            "SELECT promo_usd, refusal_usd, review_usd, review_error FROM scenarios WHERE scenario = 'base'").fetchone()
    data["cuts"] = [
        (review + error * refusal) / (promo - error * promo + error * refusal),
        (refusal - review - error * refusal) / (refusal + error * promo - error * refusal),
    ]
    text = json.dumps(data, default=str).replace("</", "<\\/")
    (HERE / "index.html").write_text((HERE / "template.html").read_text().replace("__DATA__", text))
    print("Wrote dashboard/index.html and dashboard/tableau_data/")


if __name__ == "__main__":
    main()
