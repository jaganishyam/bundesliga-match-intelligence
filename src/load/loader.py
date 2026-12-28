"""Loads the clean tables into PostgreSQL."""
from sqlalchemy import bindparam, text

from src.load.upsert import upsert, upsert_conn

FIXTURE = ["league_shortcut", "season_start_year", "home_team_id", "away_team_id"]


def load_dimensions(engine, tables):
    """Leagues, teams and venues first, the facts point to them."""
    return (
        upsert(engine, tables["dim_league"], "dim_league", ["league_shortcut"])
        + upsert(engine, tables["dim_team"], "dim_team", ["team_id"])
        + upsert(engine, tables["dim_venue"], "dim_venue", ["venue_id"])
    )


def load_matches(engine, matches):
    """Upsert on match_id.

    If volunteers deleted a match and entered it again, the same fixture comes back
    with a new id. The old row has to go first or the UNIQUE constraint fails.
    """
    with engine.begin() as conn:
        matches[["match_id"] + FIXTURE].to_sql("stg_fixture", conn, if_exists="replace", index=False,
                                               method="multi", chunksize=1000)
        conn.execute(text("""
            DELETE FROM fact_match m USING stg_fixture s
            WHERE m.league_shortcut = s.league_shortcut AND m.season_start_year = s.season_start_year
              AND m.home_team_id = s.home_team_id AND m.away_team_id = s.away_team_id
              AND m.match_id <> s.match_id
        """))
        conn.execute(text("DROP TABLE stg_fixture"))
        return upsert_conn(conn, matches, "fact_match", ["match_id"])


def load_goals(engine, goals, match_ids):
    """Goals of a match are replaced as a set, because volunteers edit and delete them."""
    delete = text("DELETE FROM fact_goal WHERE match_id IN :ids").bindparams(bindparam("ids", expanding=True))
    with engine.begin() as conn:
        if match_ids:
            conn.execute(delete, {"ids": match_ids})
        return upsert_conn(conn, goals, "fact_goal", ["goal_id"])


def load_rejects(engine, rejects):
    return upsert(engine, rejects.drop_duplicates(["record_type", "record_id", "reason"]),
                  "etl_reject", ["record_type", "record_id", "reason"])


def set_meta(engine, key, value):
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO app_meta VALUES (:k, :v)
                    ON CONFLICT (meta_key) DO UPDATE SET meta_value = EXCLUDED.meta_value"""),
            {"k": key, "v": value},
        )
