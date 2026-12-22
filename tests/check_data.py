"""Check the simulated data. Exits with an error if any check fails.

Run: .venv/bin/python tests/check_data.py
"""
import sys
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent.parent / "data"

# Each query counts bad rows, so the right answer is always 0.
MUST_BE_ZERO = {
    "logins before sign-up":
        "SELECT count(*) FROM logins JOIN users USING (user_id) WHERE login_at < signup_at",
    "rides before sign-up":
        "SELECT count(*) FROM rides JOIN users USING (user_id) WHERE requested_at < signup_at",
    "cards added before sign-up":
        "SELECT count(*) FROM user_cards JOIN users USING (user_id) WHERE added_at < signup_at",
    "claims before sign-up":
        "SELECT count(*) FROM promo_claims JOIN users USING (user_id) WHERE claimed_at < signup_at",
    "events outside the 12 weeks":
        """SELECT count(*) FROM (
             SELECT signup_at AS t FROM users UNION ALL SELECT login_at FROM logins
             UNION ALL SELECT requested_at FROM rides UNION ALL SELECT claimed_at FROM promo_claims)
           WHERE t < '2026-01-05' OR t >= TIMESTAMP '2026-01-05' + INTERVAL 84 DAY""",
    "rows pointing to a missing user":
        """SELECT count(*) FROM (
             SELECT user_id FROM logins UNION ALL SELECT user_id FROM rides
             UNION ALL SELECT user_id FROM user_cards UNION ALL SELECT user_id FROM promo_claims
             UNION ALL SELECT referrer_id FROM referrals UNION ALL SELECT referred_id FROM referrals)
           ANTI JOIN users USING (user_id)""",
    "accounts with two new-user claims":
        """SELECT count(*) FROM (SELECT user_id FROM promo_claims WHERE promo_id = 'NEWUSER'
           GROUP BY user_id HAVING count(*) > 1)""",
    "new-user claims without one matching discounted ride":
        """SELECT count(*) FROM (
             SELECT c.claim_id FROM promo_claims c
             LEFT JOIN rides r ON r.user_id = c.user_id AND r.discount_usd > 0
               AND r.requested_at BETWEEN c.claimed_at AND c.claimed_at + INTERVAL 2 MINUTE
             WHERE c.promo_id = 'NEWUSER' GROUP BY c.claim_id HAVING count(r.ride_id) <> 1)""",
    "discounted rides without a claim":
        """SELECT count(*) FROM rides WHERE discount_usd > 0 AND user_id NOT IN
           (SELECT user_id FROM promo_claims WHERE promo_id = 'NEWUSER')""",
    "referral claims without a referral and a finished ride":
        """SELECT count(*) FROM promo_claims c WHERE promo_id = 'REFERRAL' AND NOT EXISTS (
             SELECT 1 FROM referrals f JOIN rides r ON r.user_id = f.referred_id
             WHERE f.referrer_id = c.user_id AND f.referred_id = c.referred_id
               AND r.requested_at < c.claimed_at)""",
    "friends paid for twice":
        """SELECT count(*) FROM (SELECT referred_id FROM promo_claims WHERE promo_id = 'REFERRAL'
           GROUP BY referred_id HAVING count(*) > 1)""",
    "referrers who joined after their friend":
        """SELECT count(*) FROM referrals f JOIN users u ON u.user_id = f.referrer_id
           WHERE u.signup_at > f.referred_at""",
    "discounts larger than the fare":
        "SELECT count(*) FROM rides WHERE discount_usd > fare_usd",
    "audits of claims after week 8":
        """SELECT count(*) FROM audits JOIN promo_claims USING (claim_id)
           WHERE claimed_at >= TIMESTAMP '2026-01-05' + INTERVAL 56 DAY""",
    "audits that disagree with the truth":
        """SELECT count(*) FROM audits JOIN truth.claim_truth USING (claim_id)
           WHERE (outcome = 'abusive') <> is_abusive""",
    "claims without a true label":
        "SELECT count(*) FROM promo_claims ANTI JOIN truth.claim_truth USING (claim_id)",
    "pattern D accounts before week 9":
        """SELECT count(*) FROM users JOIN truth.user_truth USING (user_id)
           WHERE pattern = 'D_careful_ring' AND signup_at < TIMESTAMP '2026-01-05' + INTERVAL 56 DAY""",
    "pattern D accounts linked to anyone by phone or card":
        """WITH ring AS (SELECT user_id FROM truth.user_truth WHERE pattern = 'D_careful_ring')
           SELECT (SELECT count(*) FROM user_cards SEMI JOIN ring USING (user_id))
                + (SELECT count(*) FROM (SELECT device_id FROM logins GROUP BY device_id
                     HAVING count(DISTINCT user_id) > 1 AND bool_or(user_id IN (FROM ring))))""",
    "answer columns visible to the analyst":
        """SELECT count(*) FROM duckdb_columns() WHERE database_name = 'promo'
           AND column_name IN ('is_fake', 'is_abusive', 'pattern', 'lookalike', 'group_name')""",
}

# The world must be neither trivial nor impossible: (query, lowest, highest).
MUST_BE_BETWEEN = {
    "genuine accounts":
        ("SELECT count(*) FROM truth.user_truth WHERE NOT is_fake", 38_000, 41_000),
    "fake accounts":
        ("SELECT count(*) FROM truth.user_truth WHERE is_fake", 2_800, 4_200),
    "share of claims that are abusive":
        ("SELECT avg(is_abusive::INT) FROM truth.claim_truth", 0.06, 0.18),
    "abusive share, weeks 9-12":
        ("""SELECT avg(is_abusive::INT) FROM truth.claim_truth JOIN promo_claims USING (claim_id)
            WHERE claimed_at >= TIMESTAMP '2026-01-05' + INTERVAL 56 DAY""", 0.05, 0.20),
    "abusive claims in the audit sample":
        ("SELECT count(*) FROM audits WHERE outcome = 'abusive'", 150, 600),
    "gap between audited and true abuse rate, weeks 1-8":
        ("""SELECT abs((SELECT avg((outcome = 'abusive')::INT) FROM audits)
              - (SELECT avg(is_abusive::INT) FROM truth.claim_truth JOIN promo_claims USING (claim_id)
                 WHERE claimed_at < TIMESTAMP '2026-01-05' + INTERVAL 56 DAY))""", 0, 0.03),
    # The simple rule should be useful but clearly imperfect.
    "one-claim-per-device rule: share of flags that are right":
        ("SELECT avg(is_abusive::INT) FROM simple_rule WHERE flagged", 0.40, 0.90),
    "one-claim-per-device rule: share of abuse caught":
        ("SELECT avg(flagged::INT) FROM simple_rule WHERE is_abusive", 0.40, 0.90),
}

SIMPLE_RULE = """
CREATE TEMP TABLE simple_rule AS
WITH new_user AS (
  SELECT c.claim_id, c.claimed_at, l.device_id
  FROM promo_claims c
  JOIN logins l ON l.user_id = c.user_id AND l.login_at <= c.claimed_at
  WHERE c.promo_id = 'NEWUSER'
  QUALIFY row_number() OVER (PARTITION BY c.claim_id ORDER BY l.login_at DESC) = 1
)
SELECT claim_id, is_abusive,
       row_number() OVER (PARTITION BY device_id ORDER BY claimed_at, claim_id) > 1 AS flagged
FROM new_user JOIN truth.claim_truth USING (claim_id)
"""


def main():
    con = duckdb.connect(str(DATA / "promo.duckdb"), read_only=True)
    con.execute(f"ATTACH '{DATA / 'truth.duckdb'}' AS truth (READ_ONLY)")
    con.execute(SIMPLE_RULE)
    failed = 0

    for name, sql in MUST_BE_ZERO.items():
        bad = con.execute(sql).fetchone()[0]
        failed += bad != 0
        print(f"{'PASS' if bad == 0 else 'FAIL'}  {name}: {bad}")
    for name, (sql, low, high) in MUST_BE_BETWEEN.items():
        value = con.execute(sql).fetchone()[0]
        ok = value is not None and low <= value <= high
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {value:,.3f} (expected {low:,} to {high:,})")

    print(f"\n{failed} failed" if failed else "\nAll checks passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
