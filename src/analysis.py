"""Runs 03_analysis_queries.sql and saves every answer, so the app can show them."""
import re
import time

import pandas as pd
from sqlalchemy import text

from src.config import SQL_DIR

HEADER = re.compile(r"^-- Q(\d+[a-z]?)\. (.+)$", re.MULTILINE)


def read_queries(path=None):
    """Split the .sql file into {number: (title, note, sql)}."""
    content = (path or SQL_DIR / "03_analysis_queries.sql").read_text(encoding="utf-8")
    parts = HEADER.split(content)[1:]
    queries = {}
    for number, title, body in zip(parts[0::3], parts[1::3], parts[2::3]):
        lines = body.strip().splitlines()
        note = [line[3:] for line in lines if line.startswith("-- ")]
        sql = "\n".join(line for line in lines if not line.startswith("--")).strip().rstrip(";")
        queries[number] = (title.strip(), " ".join(note), sql)
    return queries


def run_query(engine, number):
    """Answer of one query as a DataFrame."""
    with engine.connect() as conn:
        return pd.read_sql(text(_escape(read_queries()[number][2])), conn)


def _escape(sql):
    # SQLAlchemy reads ':name' as a parameter. '::INT' is fine, "':'" is not.
    return re.sub(r"(?<!:):(?!:)", r"\\:", sql)


def save_answers(engine):
    """Run all queries and store the results as JSON."""
    queries = read_queries()
    for number, (title, note, sql) in queries.items():
        started = time.perf_counter()
        with engine.begin() as conn:
            result = pd.read_sql(text(_escape(sql)), conn)
            runtime = (time.perf_counter() - started) * 1000
            for column in result.select_dtypes("object"):
                result[column] = result[column].map(lambda v: v.isoformat() if hasattr(v, "isoformat") else v)
            conn.execute(
                text("""
                    INSERT INTO analysis_result (query_no, title, note, sql_text, result_json, runtime_ms, refreshed_at)
                    VALUES (:no, :title, :note, :sql, :json, :ms, now())
                    ON CONFLICT (query_no) DO UPDATE SET
                        title = EXCLUDED.title, note = EXCLUDED.note, sql_text = EXCLUDED.sql_text,
                        result_json = EXCLUDED.result_json, runtime_ms = EXCLUDED.runtime_ms, refreshed_at = now()
                """),
                {"no": number, "title": title, "note": note, "sql": sql,
                 "json": result.to_json(orient="split", index=False, force_ascii=False), "ms": runtime},
            )
    return len(queries)
