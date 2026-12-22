"""Check the account groups and signals. Exits with an error if any check fails.

Run after run_sql.py: .venv/bin/python tests/check_signals.py
"""
import re
import shutil
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from run_sql import DATA, build  # noqa: E402

# Awkward moments on purpose: mid-morning, evening, and one second past midnight.
CUTOFFS = ["2026-01-20 10:17:00", "2026-02-14 19:43:10", "2026-03-25 00:00:01"]
TIME_COLUMNS = {
    "users": "signup_at", "logins": "login_at", "user_cards": "added_at", "rides": "requested_at",
    "promo_claims": "claimed_at", "referrals": "referred_at", "audits": "audited_at",
}
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}{': ' + str(detail) if detail != '' else ''}")


def signals(path, cutoff=None):
    with duckdb.connect(str(path), read_only=True) as con:
        where = f"WHERE claimed_at <= '{cutoff}'" if cutoff else ""
        return con.execute(f"SELECT * FROM claim_signals {where} ORDER BY claim_id").fetchall()


def check_no_future(cutoff):
    """Delete everything after the cutoff, rebuild, and compare earlier claims."""
    with tempfile.TemporaryDirectory() as tmp:
        raw, out = Path(tmp) / "promo.duckdb", Path(tmp) / "analysis.duckdb"
        shutil.copy(DATA / "promo.duckdb", raw)
        with duckdb.connect(str(raw)) as con:
            for table, column in TIME_COLUMNS.items():
                con.execute(f"DELETE FROM {table} WHERE {column} > '{cutoff}'")
        build(raw, out)
        full, cut = signals(DATA / "analysis.duckdb", cutoff), signals(out)
    different = sum(a != b for a, b in zip(full, cut)) + abs(len(full) - len(cut))
    return (f"signals unchanged when data after {cutoff} is deleted",
            bool(full) and different == 0, f"{len(full):,} claims, {different} different")


def check_groups(con, day):
    """Rebuild one day's groups in Python with a different method and compare."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for user, kind, link in con.execute(
            "SELECT user_id, link_type, link_id FROM links WHERE first_seen < ?::DATE", [day]).fetchall():
        parent[find(("user", user))] = find((kind, link))
    members = defaultdict(set)
    for node in list(parent):
        if node[0] == "user":
            members[find(node)].add(node[1])
    expected = {frozenset(m) for m in members.values() if len(m) > 1}

    members = defaultdict(set)
    for user, group in con.execute(
            "SELECT user_id, group_id FROM account_groups WHERE day = ?::DATE", [day]).fetchall():
        members[group].add(user)
    actual = {frozenset(m) for m in members.values()}
    check(f"groups on {day} match an independent method", bool(expected) and expected == actual,
          f"{len(actual):,} groups, largest {max(map(len, actual), default=0)}")


def main():
    used = [f.name for f in (ROOT / "sql").glob("*.sql")
            if re.search(r"truth|is_abusive|is_fake|lookalike", f.read_text(), re.I)]
    check("SQL never mentions the hidden answers", not used, used or "")

    with duckdb.connect(str(DATA / "analysis.duckdb"), read_only=True) as con:
        con.execute(f"ATTACH '{DATA / 'promo.duckdb'}' AS raw (READ_ONLY)")

        def count(sql):
            return con.execute(sql).fetchone()[0]

        check("every claim has exactly one row of signals",
              count("SELECT count(*) FROM claim_signals") == count("SELECT count(*) FROM raw.promo_claims")
              == count("SELECT count(DISTINCT claim_id) FROM claim_signals"))
        bad = count("""SELECT count(*) FROM claim_signals WHERE minutes_to_first_use IS NULL
                       OR minutes_to_first_use < 0 OR older_never_paid_share NOT BETWEEN 0 AND 1
                       OR older_members >= group_size OR device_prior_claims >= group_size
                       OR card_prior_claims >= group_size OR device_signups_24h > group_size""")
        check("no impossible signal values", bad == 0, bad)
        for day in ("2026-01-20", "2026-02-25", "2026-03-29"):
            check_groups(con, day)

    with ThreadPoolExecutor() as pool:  # each cutoff uses its own copy of the data
        for result in pool.map(check_no_future, CUTOFFS):
            check(*result)

    print(f"\n{failed} failed" if failed else "\nAll checks passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
