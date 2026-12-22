"""Lock the rules before the final test, or check that they have not changed.

  .venv/bin/python lock_rules.py          create rules.lock.json (once only)
  .venv/bin/python lock_rules.py --check  compare the current rules with the lock
"""
import hashlib
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / "rules.lock.json"
RULE_FILES = ["01_staging.sql", "02_groups.sql", "03_signals.sql", "04_decisions.sql"]


def current_rules():
    with duckdb.connect(str(ROOT / "data" / "analysis.duckdb"), read_only=True) as con:
        bands = con.execute("SELECT score_range, audited_claims, abusive_claims, p_abuse "
                            "FROM band_probability ORDER BY band").fetchall()
        scenarios = con.execute("SELECT * FROM scenarios ORDER BY scenario").fetchall()
    return {
        "sql_sha256": {f: hashlib.sha256((ROOT / "sql" / f).read_bytes()).hexdigest() for f in RULE_FILES},
        "chance_of_abuse": [list(b) for b in bands],
        "scenarios": [list(s) for s in scenarios],
    }


def main():
    now = current_rules()
    if "--check" in sys.argv:
        locked = json.loads(LOCK.read_text())
        changed = [k for k in now if now[k] != locked.get(k)]
        print(f"FAIL  rules changed since the lock: {changed}" if changed else "PASS  rules match the lock")
        sys.exit(bool(changed))
    if LOCK.exists():
        sys.exit("rules.lock.json already exists. Changing locked rules would spoil the final test.")
    LOCK.write_text(json.dumps(now, indent=2) + "\n")
    print("Rules locked in rules.lock.json")


if __name__ == "__main__":
    main()
