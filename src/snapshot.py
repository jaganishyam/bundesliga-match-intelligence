"""Copies the tables the app needs into one SQLite file (data/bundesliga.db).

PostgreSQL is the real database. The snapshot is for opening the app on a machine
without a PostgreSQL server: the app reads it when no database is reachable.
"""
import sqlite3
from datetime import date, datetime

import pandas as pd
from sqlalchemy import text

from src.config import SNAPSHOT_PATH

TABLES = {
    "dim_league": "SELECT * FROM dim_league",
    "dim_team": "SELECT * FROM dim_team",
    "dim_venue": "SELECT * FROM dim_venue",
    "season_status": "SELECT * FROM season_status",
    "mart_team_match": "SELECT * FROM mart_team_match",
    "mart_league_table": "SELECT * FROM mart_league_table",
    "mart_home_advantage": "SELECT * FROM mart_home_advantage",
    "mart_goal_minutes": "SELECT * FROM mart_goal_minutes",
    "mart_expected_points": "SELECT * FROM mart_expected_points",
    "mart_comeback": "SELECT * FROM mart_comeback",
    "mart_sim_accuracy": "SELECT * FROM mart_sim_accuracy",
    "sim_results": "SELECT * FROM sim_results",
    "model_param": "SELECT * FROM model_param",
    "model_metric": "SELECT * FROM model_metric",
    "model_calibration": "SELECT * FROM model_calibration",
    "table_validation": "SELECT * FROM table_validation",
    "validation_exception": "SELECT * FROM validation_exception",
    "analysis_result": "SELECT * FROM analysis_result",
    "etl_run_log": "SELECT * FROM etl_run_log WHERE status <> 'RUNNING' ORDER BY run_id DESC LIMIT 200",
    "dq_results": "SELECT * FROM dq_results WHERE run_id = (SELECT MAX(run_id) FROM dq_results)",
    "etl_reject": "SELECT * FROM etl_reject",
    "app_meta": "SELECT * FROM app_meta",
}
INDEXES = [
    "CREATE INDEX i1 ON mart_team_match (team_id, kickoff_utc)",
    "CREATE INDEX i2 ON mart_league_table (league_shortcut, season_start_year, matchday)",
    "CREATE INDEX i3 ON sim_results (league_shortcut, season_start_year, as_of_matchday)",
]


def _plain(value):
    """SQLite has no timestamp, so dates are stored as ISO text."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def export_snapshot(engine):
    """Write a fresh file next to the old one and swap them at the end."""
    temp = SNAPSHOT_PATH.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    rows = 0
    target = sqlite3.connect(temp)
    try:
        with engine.connect() as conn:
            for table, query in TABLES.items():
                df = pd.read_sql(text(query), conn, coerce_float=True)
                for column in df.columns:
                    if pd.api.types.is_datetime64_any_dtype(df[column]):
                        df[column] = df[column].dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                    elif df[column].dtype == object:
                        df[column] = df[column].map(_plain)
                df.to_sql(table, target, index=False)
                rows += len(df)
        for statement in INDEXES:
            target.execute(statement)
        target.commit()
        target.execute("VACUUM")
    finally:
        target.close()
    temp.replace(SNAPSHOT_PATH)
    return rows
