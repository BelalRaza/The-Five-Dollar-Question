"""Check scores, probabilities and actions. Exits with an error if any check fails.

Run after run_sql.py: .venv/bin/python tests/check_decisions.py
"""
import sys
from collections import defaultdict
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent.parent / "data"
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}{': ' + str(detail) if detail != '' else ''}")


def costs(p, promo, refusal, review, error):
    allow, withhold = p * promo, (1 - p) * refusal
    return allow, withhold, review + error * (allow + withhold)


def zone(p, *settings):
    c = costs(p, *settings)
    return ("allow", "withhold", "review")[c.index(min(c))]


def expected_actions(rows, settings, per_week):
    """Repeat the daily review queue in plain Python."""
    days, result = defaultdict(list), {}
    for claim_id, day, at, p in rows:
        days[day].append((claim_id, at, p))
    for day, claims in days.items():
        d = day.isoweekday()
        slots = d * per_week // 7 - (d - 1) * per_week // 7
        queue = []
        for claim_id, at, p in claims:
            allow, withhold, review = costs(p, *settings)
            result[claim_id] = "allow" if allow <= withhold else "withhold"
            if review < min(allow, withhold):
                queue.append((round(review - min(allow, withhold), 9), at, claim_id))
        for _, _, claim_id in sorted(queue)[:slots]:
            result[claim_id] = "review"
    return result


def main():
    con = duckdb.connect(str(DATA / "analysis.duckdb"), read_only=True)
    con.execute(f"ATTACH '{DATA / 'promo.duckdb'}' AS raw (READ_ONLY)")

    def rows(sql):
        return con.execute(sql).fetchall()

    base = (5, 6, 1, 0.1)
    cuts = [next(i / 1000 for i in range(1001) if zone(i / 1000, *base) == z) for z in ("review", "withhold")]
    check("cut-offs match the design (about 31% and 75%)",
          abs(cuts[0] - 0.314) < 0.002 and abs(cuts[1] - 0.746) < 0.002, cuts)
    check("base settings match the design",
          tuple(round(v, 6) for v in rows("SELECT * EXCLUDE (scenario) FROM scenarios WHERE scenario = 'base'")[0])
          == (*base, 100))

    bands = rows("SELECT audited_claims, abusive_claims, p_abuse FROM band_probability ORDER BY band")
    check("six bands, each with 50+ audited claims", len(bands) == 6 and min(b[0] for b in bands) >= 50,
          [b[0] for b in bands])
    check("chance of abuse rises with every band", all(a[2] < b[2] for a, b in zip(bands, bands[1:])),
          [round(b[2], 3) for b in bands])
    allowed = rows("SELECT count(*), count(*) FILTER (outcome = 'abusive') FROM raw.audits WHERE audited_at < '2026-03-02'")[0]
    check("probabilities use exactly the audits finished before week 9",
          (sum(b[0] for b in bands), sum(b[1] for b in bands)) == allowed, allowed)

    scenarios = rows("SELECT scenario, promo_usd, refusal_usd, review_usd, review_error, reviews_per_week FROM scenarios ORDER BY 1")
    check("base case plus 8 what-if scenarios", len(scenarios) == 9)
    claims = rows("""SELECT claim_id, claim_day, claimed_at, p_abuse FROM claims
                     JOIN claim_scores USING (claim_id) JOIN band_probability USING (band)""")
    for name, *settings, per_week in scenarios:
        actual = dict(rows(f"SELECT claim_id, action FROM decisions WHERE scenario = '{name}'"))
        wanted = expected_actions(claims, settings, per_week)
        wrong = sum(actual.get(k) != v for k, v in wanted.items()) + abs(len(actual) - len(wanted))
        check(f"actions match an independent calculation, {name}", wrong == 0, f"{wrong} different")
    over = rows("""SELECT count(*) FROM (SELECT d.scenario FROM decisions d JOIN scenarios s USING (scenario)
                   WHERE action = 'review' GROUP BY d.scenario, d.week, s.reviews_per_week
                   HAVING count(*) > s.reviews_per_week)""")[0][0]
    check("no week goes over its review limit", over == 0, over)
    n = rows("SELECT count(*), count(DISTINCT (scenario, claim_id)) FROM decisions")[0]
    check("one decision per claim per scenario", n[0] == n[1] == len(claims) * 9, n)

    print(f"\n{failed} failed" if failed else "\nAll checks passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
