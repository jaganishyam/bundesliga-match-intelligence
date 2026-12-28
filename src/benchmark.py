"""Index proof: times the rolling form query (Q14) with EXPLAIN ANALYZE in three setups."""
from statistics import median

import pandas as pd
from sqlalchemy import text

from src.config import DOCS_DIR
from src.load.upsert import upsert

ROLLING_FORM = """
SELECT team_id, kickoff_utc,
       SUM(points) OVER (PARTITION BY team_id ORDER BY kickoff_utc, match_id
                         ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS points_last_5
FROM {source}
"""
INDEX = "idx_mart_team_match"
RUNS = 7


def _measure(conn, source):
    """Median execution time in ms and the plan of the last run."""
    times, plan = [], []
    for _ in range(RUNS):
        plan = [row[0] for row in conn.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + ROLLING_FORM.format(source=source)))]
        times.append(float(plan[-1].split(":")[1].replace("ms", "")))
    return round(median(times), 3), "\n".join(plan)


def run_benchmark(engine):
    """Before: the plain view. Then the materialized view, first without and then with its index."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM ANALYZE mart_team_match"))
    with engine.connect() as conn:
        rows = [(1, "Before: view fact_team_match, sort needed", *_measure(conn, "fact_team_match"))]
        conn.rollback()
        # DROP INDEX inside a transaction that is rolled back: the index is back afterwards.
        conn.execute(text(f"DROP INDEX {INDEX}"))
        rows.append((2, "Materialized view without index", *_measure(conn, "mart_team_match")))
        conn.rollback()
        rows.append((3, "After: materialized view with covering index", *_measure(conn, "mart_team_match")))
        conn.rollback()

    result = pd.DataFrame(rows, columns=["step_no", "setup", "median_ms", "plan_text"])
    upsert(engine, result, "index_benchmark", ["step_no"])
    _write_document(result)
    return len(result)


def _write_document(result):
    lines = [
        "# Index proof for the rolling form query (Q14)", "",
        f"Median of {RUNS} runs per setup, measured by `src/benchmark.py`.", "",
        "| Setup | Median time |", "|---|---|",
        *[f"| {r.setup} | {r.median_ms:.1f} ms |" for r in result.itertuples()], "",
        "The index already stores the rows in the order the window function needs (team, kickoff, match) "
        "and includes the points, so PostgreSQL can skip the sort step.", "", "Query:", "",
        "```sql", ROLLING_FORM.format(source="fact_team_match").strip(), "```", "",
    ]
    for r in result.itertuples():
        lines += [f"## {r.setup}", "", "```text", r.plan_text, "```", ""]
    DOCS_DIR.mkdir(exist_ok=True)
    (DOCS_DIR / "explain_analyze.md").write_text("\n".join(lines), encoding="utf-8")
