"""Data-quality rules. Every query counts the rows that break the rule.

ERROR = our own mistake or a broken structure, the marts are not refreshed.
WARN  = a gap in the volunteer data. It is stored and shown, but does not stop the run.
"""
import logging

from sqlalchemy import text

from src.run_log import DataQualityError

log = logging.getLogger("quality")

RULES = [
    # (rule, table, severity, query)
    ("home and away team are different", "fact_match", "ERROR",
     "SELECT COUNT(*) FROM fact_match WHERE home_team_id = away_team_id"),
    ("no negative scores", "fact_match", "ERROR",
     "SELECT COUNT(*) FROM fact_match WHERE LEAST(home_goals_ft, away_goals_ft, home_goals_ht, away_goals_ht) < 0"),
    ("kickoff is inside the season window (July to July)", "fact_match", "WARN",
     """SELECT COUNT(*) FROM fact_match
        WHERE kickoff_utc < make_date(season_start_year, 7, 1)
           OR kickoff_utc >= make_date(season_start_year + 1, 7, 15)"""),
    ("every goal belongs to a match", "fact_goal", "ERROR",
     "SELECT COUNT(*) FROM fact_goal g LEFT JOIN fact_match m USING (match_id) WHERE m.match_id IS NULL"),
    ("no season has more than 306 matches", "fact_match", "ERROR",
     "SELECT COUNT(*) FROM season_status WHERE matches > 306"),
    ("every team plays 34 matches in a complete season", "fact_match", "ERROR",
     """SELECT COUNT(*) FROM (
            SELECT 1 FROM fact_team_match JOIN season_status USING (league_shortcut, season_start_year)
            WHERE is_complete GROUP BY league_shortcut, season_start_year, team_id HAVING COUNT(*) <> 34) x"""),
    ("Elo is never empty and stays between 1000 and 2200", "elo_rating", "ERROR",
     """SELECT COUNT(*) FROM elo_rating
        WHERE rating_before IS NULL OR rating_after IS NULL
           OR rating_before NOT BETWEEN 1000 AND 2200 OR rating_after NOT BETWEEN 1000 AND 2200"""),
    ("every played match has two Elo rows", "elo_rating", "ERROR",
     """SELECT COUNT(*) FROM (
            SELECT m.match_id FROM fact_match m LEFT JOIN elo_rating e USING (match_id)
            WHERE m.is_finished AND m.home_goals_ft IS NOT NULL
            GROUP BY m.match_id HAVING COUNT(e.team_id) <> 2) x"""),
    ("no leakage: rating before a match = rating after the previous one", "elo_rating", "ERROR",
     """SELECT COUNT(*) FROM (
            SELECT rating_before, LAG(rating_after) OVER (
                       PARTITION BY e.team_id, m.league_shortcut, m.season_start_year
                       ORDER BY m.kickoff_utc, m.match_id) AS last_rating
            FROM elo_rating e JOIN fact_match m USING (match_id)) x
        WHERE ABS(rating_before - last_rating) > 0.011"""),
    ("win, draw and loss probabilities sum to 1", "match_prediction", "ERROR",
     "SELECT COUNT(*) FROM match_prediction WHERE ABS(p_home + p_draw + p_away - 1) > 0.001"),
    ("title chances sum to 1 per simulation", "sim_results", "ERROR",
     """SELECT COUNT(*) FROM (
            SELECT 1 FROM sim_results GROUP BY league_shortcut, season_start_year, as_of_matchday
            HAVING ABS(SUM(p_title) - 1) > 0.001) x"""),
    ("relegation chances sum to 3 per simulation", "sim_results", "ERROR",
     """SELECT COUNT(*) FROM (
            SELECT 1 FROM sim_results GROUP BY league_shortcut, season_start_year, as_of_matchday
            HAVING ABS(SUM(p_relegation) - 3) > 0.002) x"""),
    ("every past season is complete (306 finished matches)", "fact_match", "WARN",
     "SELECT COUNT(*) FROM season_status WHERE NOT is_complete"),
    ("finished matches have a final score", "fact_match", "WARN",
     "SELECT COUNT(*) FROM fact_match WHERE is_finished AND (home_goals_ft IS NULL OR away_goals_ft IS NULL)"),
    ("finished matches have a halftime score", "fact_match", "WARN",
     "SELECT COUNT(*) FROM fact_match WHERE is_finished AND home_goals_ht IS NULL"),
    ("halftime score is not higher than the final score", "fact_match", "WARN",
     "SELECT COUNT(*) FROM fact_match WHERE home_goals_ht > home_goals_ft OR away_goals_ht > away_goals_ft"),
    ("number of goal rows matches the final score", "fact_goal", "WARN",
     """SELECT COUNT(*) FROM (
            SELECT m.match_id FROM fact_match m LEFT JOIN fact_goal g USING (match_id)
            WHERE m.is_finished AND m.home_goals_ft IS NOT NULL
            GROUP BY m.match_id HAVING COUNT(g.goal_id) <> m.home_goals_ft + m.away_goals_ft) x"""),
    ("points match the API table, or the reason is documented", "table_validation", "WARN",
     """SELECT COUNT(*) FROM table_validation v
        WHERE points_diff <> 0 AND NOT EXISTS (
            SELECT 1 FROM validation_exception e
            WHERE e.league_shortcut = v.league_shortcut AND e.season_start_year = v.season_start_year
              AND e.team_id = v.team_id AND e.is_documented)"""),
    ("every season has 18 rows in the API table", "table_validation", "WARN",
     """SELECT COUNT(*) FROM season_status s
        WHERE (SELECT COUNT(*) FROM table_validation v
               WHERE v.league_shortcut = s.league_shortcut AND v.season_start_year = s.season_start_year) <> 18"""),
    ("one club name belongs to one team id", "dim_team", "WARN",
     "SELECT COUNT(*) FROM (SELECT 1 FROM dim_team GROUP BY LOWER(team_name) HAVING COUNT(*) > 1) x"),
]


def run_checks(engine, run_id):
    """Run all rules, store the results and stop the pipeline if an ERROR rule failed."""
    broken = []
    for name, table, severity, query in RULES:
        with engine.begin() as conn:
            failed = conn.execute(text(query)).scalar()
            conn.execute(
                text("""INSERT INTO dq_results (run_id, rule_name, table_name, severity, passed, failed_rows)
                        VALUES (:run, :rule, :table, :sev, :ok, :n)"""),
                {"run": run_id, "rule": name, "table": table, "sev": severity, "ok": failed == 0, "n": failed},
            )
        if failed:
            log.warning("%s rule failed: %s (%s rows)", severity, name, failed)
            if severity == "ERROR":
                broken.append(f"{name} ({failed} rows)")
    if broken:
        raise DataQualityError("Marts not refreshed. " + "; ".join(broken))
    return len(RULES)
