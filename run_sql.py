"""Run the SQL files in order and save the results to data/analysis.duckdb.

The hidden answers in truth.duckdb are never attached here.

Run: .venv/bin/python run_sql.py
"""
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def build(raw=DATA / "promo.duckdb", out=DATA / "analysis.duckdb"):
    Path(out).unlink(missing_ok=True)
    with duckdb.connect(str(out)) as con:
        con.execute(f"ATTACH '{raw}' AS raw (READ_ONLY)")
        for file in sorted((ROOT / "sql").glob("*.sql")):
            con.execute(file.read_text())


def show(con, title, sql):
    result = con.execute(sql)
    names = [d[0] for d in result.description]
    rows = [[f"{v:,.3f}" if isinstance(v, float) else str(v) for v in r] for r in result.fetchall()]
    widths = [max(map(len, column)) for column in zip(names, *rows)]
    print(f"\n{title}")
    for row in [names, *rows]:
        print("  " + "  ".join(v.ljust(w) for v, w in zip(row, widths)))


if __name__ == "__main__":
    build()
    with duckdb.connect(str(DATA / "analysis.duckdb"), read_only=True) as con:
        show(con, "How often each signal is right (audited claims, weeks 1-8)",
             "SELECT * FROM signal_quality ORDER BY signal, band")
        show(con, "Chance of abuse by score",
             "SELECT * EXCLUDE (band) FROM band_probability ORDER BY band")
        show(con, "Decisions, weeks 1-8, base case",
             """SELECT action, count(*) AS claims, round(count(*) / 8, 1) AS per_week,
                       count(*) FILTER (review_is_best) AS wanted_review
                FROM decisions WHERE scenario = 'base' AND week <= 8 GROUP BY action ORDER BY action""")
        show(con, "Cost on audited claims (optimistic, not the final test)",
             "SELECT * FROM training_check ORDER BY policy")
