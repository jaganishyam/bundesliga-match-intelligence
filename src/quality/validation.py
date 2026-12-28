"""Compares the rebuilt tables with the official ones and explains every difference.

One thing to know: getbltable in OpenLigaDB is calculated from the match results.
It does not contain points deductions. SV Sandhausen has 43 points there for
2015/16, although the club finished with 40. So a difference of zero is not enough
to say "this is the real final table", and the deductions are added from
config/points_deductions.csv.
"""
import pandas as pd
from sqlalchemy import text

from src.config import CONFIG_DIR
from src.load.upsert import upsert_conn

KEYS = ["league_shortcut", "season_start_year", "team_id"]


def build_validation(engine, official):
    """Fill table_validation and validation_exception. Returns the number of differences."""
    computed = pd.read_sql(
        """SELECT league_shortcut, season_start_year, team_id,
                  SUM(points)::INT AS computed_points, COUNT(*)::INT AS played
           FROM fact_team_match GROUP BY 1, 2, 3""", engine)
    # Left join on the official side: a team without any match still shows up with 0 points.
    merged = official.merge(computed, on=KEYS, how="left").fillna({"computed_points": 0, "played": 0})
    teams = pd.read_sql("SELECT team_id FROM dim_team", engine)["team_id"]
    merged = merged[merged["team_id"].isin(teams)]
    merged["points_diff"] = merged["computed_points"] - merged["official_points"]

    with engine.begin() as conn:
        upsert_conn(conn, merged[KEYS + ["official_points", "computed_points", "points_diff"]], "table_validation", KEYS)
        conn.execute(text("DELETE FROM validation_exception"))
        for row in merged[merged["points_diff"] != 0].itertuples():
            reason, known = explain(conn, row)
            _add(conn, row, "differs_from_api_table", row.points_diff, reason, known)
        _add_deductions(conn)
    return int((merged["points_diff"] != 0).sum())


def explain(conn, row):
    """Look for the reason of one difference in our own data."""
    if row.played < 34:
        return f"Only {int(row.played)} of 34 matches have a final score in the match data", True
    bad_score = conn.execute(text("""
        SELECT COUNT(*) FROM fact_match m
        JOIN (SELECT match_id, MAX(score_home_after) AS h, MAX(score_away_after) AS a
              FROM fact_goal GROUP BY match_id) g USING (match_id)
        WHERE league_shortcut = :lg AND season_start_year = :s AND :t IN (home_team_id, away_team_id)
          AND SIGN(home_goals_ft - away_goals_ft) <> SIGN(g.h - g.a)
    """), {"lg": row.league_shortcut, "s": row.season_start_year, "t": row.team_id}).scalar()
    if bad_score:
        return (f"{bad_score} match(es) where the final score and the goal list disagree on the winner "
                "(awarded match or typing error)"), True
    return "No reason found in the data, check this team by hand", False


def _add_deductions(conn):
    """Points deductions are real, but invisible in the API table."""
    for d in pd.read_csv(CONFIG_DIR / "points_deductions.csv").itertuples():
        row = conn.execute(text("""
            SELECT DISTINCT league_shortcut, season_start_year, team_id
            FROM fact_team_match JOIN dim_team USING (team_id)
            WHERE league_shortcut = :lg AND season_start_year = :s AND team_name LIKE :name
        """), {"lg": d.league_shortcut, "s": d.season_start_year, "name": d.team_name_like}).first()
        if row:
            _add(conn, row, "points_deduction", -d.points,
                 f"{d.points} points deducted. {d.reason}. Not part of the OpenLigaDB table.", True)


def _add(conn, row, kind, points, reason, documented):
    conn.execute(
        text("INSERT INTO validation_exception VALUES (:lg, :s, :t, :kind, :p, :r, :d)"),
        {"lg": row.league_shortcut, "s": int(row.season_start_year), "t": int(row.team_id),
         "kind": kind, "p": int(points), "r": reason, "d": documented},
    )
