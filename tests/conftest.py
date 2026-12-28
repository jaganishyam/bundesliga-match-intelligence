"""Shared test data. The database tests use their own schema and never touch the real tables."""
import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL
from src.db import run_sql_file

TEST_SCHEMA = "pytest_bundesliga"


def api_match(match_id=1, season=2024, day=1, home=1, away=2, final=(2, 1), halftime=(1, 0), goals=(), **extra):
    """A match in the same shape the OpenLigaDB API returns."""
    results = []
    if halftime:
        results.append({"resultName": "Halbzeit", "pointsTeam1": halftime[0], "pointsTeam2": halftime[1], "resultTypeID": 1})
    if final:
        results.append({"resultName": "Endergebnis", "pointsTeam1": final[0], "pointsTeam2": final[1], "resultTypeID": 2})
    match = {
        "matchID": match_id,
        "matchDateTime": f"{season}-08-{day:02d}T15:30:00",
        "matchDateTimeUTC": f"{season}-08-{day:02d}T13:30:00Z",
        "leagueName": f"1. Fußball-Bundesliga {season}/{season + 1}",
        "group": {"groupName": f"{day}. Spieltag", "groupOrderID": day},
        "team1": {"teamId": home, "teamName": f"Team {home}", "shortName": "", "teamIconUrl": None},
        "team2": {"teamId": away, "teamName": f"Team {away}", "shortName": f"T{away}", "teamIconUrl": None},
        "lastUpdateDateTime": f"{season}-08-{day:02d}T18:00:00",
        "matchIsFinished": final is not None,
        "matchResults": results,
        "goals": [
            {"goalID": match_id * 100 + i, "scoreTeam1": h, "scoreTeam2": a, "matchMinute": minute, "goalGetterID": 7,
             "goalGetterName": name, "isPenalty": False, "isOwnGoal": False, "isOvertime": False}
            for i, (h, a, minute, name) in enumerate(goals)
        ],
        "location": {"locationID": 5, "locationCity": "Köln", "locationStadium": "Stadion"},
        "numberOfViewers": 1000,
    }
    match.update(extra)
    return match


@pytest.fixture
def results():
    """Two seasons with four teams, enough to test the ratings."""
    rows, match_id = [], 0
    scores = [(2, 0), (1, 1), (0, 3), (1, 0), (2, 2), (4, 1), (0, 1), (3, 2), (1, 1), (0, 0), (2, 1), (1, 3)]
    for season in (2010, 2011):
        teams = [1, 2, 3, 4] if season == 2010 else [1, 2, 3, 5]
        pairs = [(h, a) for h in teams for a in teams if h != a]
        for day, ((home, away), (hg, ag)) in enumerate(zip(pairs, scores), start=1):
            match_id += 1
            rows.append((match_id, "bl1", season, day, pd.Timestamp(season, 8, day, 15, tz="UTC"), home, away, hg, ag, True))
    return pd.DataFrame(rows, columns=["match_id", "league_shortcut", "season_start_year", "matchday", "kickoff_utc",
                                       "home_team_id", "away_team_id", "home_goals_ft", "away_goals_ft", "is_finished"])


@pytest.fixture
def engine():
    """Empty copy of the schema in PostgreSQL. Skips the test if no database is running."""
    admin = create_engine(DATABASE_URL, connect_args={"connect_timeout": 3})
    try:
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE"))
            conn.execute(text(f"CREATE SCHEMA {TEST_SCHEMA}"))
    except Exception as error:
        pytest.skip(f"PostgreSQL is not reachable: {error}")
    test_engine = create_engine(DATABASE_URL, connect_args={"options": f"-csearch_path={TEST_SCHEMA}"})
    run_sql_file(test_engine, "01_schema.sql")
    yield test_engine
    test_engine.dispose()
    with admin.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {TEST_SCHEMA} CASCADE"))
    admin.dispose()
