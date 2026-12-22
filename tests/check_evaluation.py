"""Recalculate the final test in plain Python and compare. Exits with an error on a mismatch.

Run after evaluate.py: .venv/bin/python tests/check_evaluation.py
"""
import sys
from datetime import datetime
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent.parent / "data"
TEST_START = datetime(2026, 3, 2)


def read(name, sql):
    with duckdb.connect(str(DATA / f"{name}.duckdb"), read_only=True) as con:
        return con.execute(sql).fetchall()


def main():
    truth = dict(read("truth", "SELECT claim_id, is_abusive FROM claim_truth"))
    test_claims = [i for i, at in read("promo", "SELECT claim_id, claimed_at FROM promo_claims") if at >= TEST_START]
    phone = dict(read("analysis", "SELECT claim_id, device_prior_claims FROM claim_signals"))
    saved = {(s, p): (n, net) for s, p, n, net in
             read("results", "SELECT scenario, policy, claims, net_saving_usd FROM policy_results")}
    failed = 0
    for scenario, promo, refusal, review, error in read(
            "analysis", "SELECT scenario, promo_usd, refusal_usd, review_usd, review_error FROM scenarios ORDER BY 1"):
        ours = {i: (a, p) for i, a, p in read(
            "analysis", f"SELECT claim_id, action, p_abuse FROM decisions WHERE scenario = '{scenario}'")}
        policies = {
            "1. Allow everything": lambda i: "allow",
            "2. One claim per phone": lambda i: "withhold" if phone[i] else "allow",
            "3. Our score": lambda i: ours[i][0],
            "4. Our score, no reviewers":
                lambda i: "allow" if ours[i][1] * promo <= (1 - ours[i][1]) * refusal else "withhold",
        }
        for policy, act in policies.items():
            # Net saving is the cost of allowing everything minus the policy's cost.
            net = 0
            for i in test_claims:
                bad, action = truth[i], act(i)
                mistake = promo if bad else refusal
                cost = {"allow": promo if bad else 0, "withhold": 0 if bad else refusal,
                        "review": review + error * mistake}[action]
                net += (promo if bad else 0) - cost
            n, value = saved[scenario, policy]
            ok = n == len(test_claims) and abs(net - value) < 0.01
            failed += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {scenario}, {policy}: ${net:,.2f}")
    print(f"\n{failed} failed" if failed else "\nAll checks passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
