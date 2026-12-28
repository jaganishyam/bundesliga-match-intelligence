"""Tests that need PostgreSQL. They are skipped when no database is running."""
import pandas as pd
import pytest
from sqlalchemy import text

from src.analysis import read_queries, run_query
from src.load.loader import load_dimensions, load_goals, load_matches
from src.quality.checks import run_checks
from src.quality.validation import build_validation
from src.run_log import DataQualityError, run_step
from src.transform.flatten import flatten_seasons, flatten_table
from tests.conftest import api_match


def load(engine, raw):
    tables = flatten_seasons({("bl1", 2024): raw})
    load_dimensions(engine, tables)
    load_matches(engine, tables["fact_match"])
    load_goals(engine, tables["fact_goal"], tables["fact_match"]["match_id"].tolist())


def scalar(engine, query):
    with engine.connect() as conn:
        return conn.execute(text(query)).scalar()


@pytest.fixture
def small_season():
    """Three teams, everybody plays everybody once at home.

    By hand:
    1-2 2:1, 1-3 1:1, 2-1 0:2, 2-3 1:0, 3-1 2:2, 3-2 0:3
    Team 1: W D W D = 8 points, goals 7:4
    Team 2: L L W W = 6 points, goals 5:4
    Team 3: D L D L = 2 points, goals 3:7
    """
    scores = {(1, 2): (2, 1), (1, 3): (1, 1), (2, 1): (0, 2), (2, 3): (1, 0), (3, 1): (2, 2), (3, 2): (0, 3)}
    return [api_match(i, day=i, home=h, away=a, final=s, halftime=None) for i, ((h, a), s) in enumerate(scores.items(), start=1)]


def test_table_from_matches_equals_hand_calculation(engine, small_season):
    load(engine, small_season)
    champion = run_query(engine, "1").iloc[0]
    assert (champion["champion"], champion["points"], champion["goal_diff"], champion["goals_for"]) == ("Team 1", 8, 3, 7)
    points = pd.read_sql("SELECT team_id, SUM(points) AS p FROM fact_team_match GROUP BY 1", engine).set_index("team_id")["p"]
    assert points.to_dict() == {1: 8, 2: 6, 3: 2}


def test_loading_twice_creates_no_duplicates(engine, small_season):
    small_season[0]["goals"] = api_match(1, goals=[(1, 0, 5, "A"), (2, 0, 9, "B"), (2, 1, 80, "C")])["goals"]
    load(engine, small_season)
    load(engine, small_season)
    assert scalar(engine, "SELECT COUNT(*) FROM fact_match") == 6
    assert scalar(engine, "SELECT COUNT(*) FROM fact_goal") == 3


def test_deleted_goal_disappears_after_reload(engine):
    load(engine, [api_match(1, goals=[(1, 0, 5, "A"), (1, 1, 9, "B"), (2, 1, 80, "C")])])
    load(engine, [api_match(1, goals=[(1, 0, 5, "A"), (2, 0, 80, "C")])])
    assert scalar(engine, "SELECT COUNT(*) FROM fact_goal") == 2


def test_match_with_new_id_replaces_the_old_one(engine):
    load(engine, [api_match(1)])
    load(engine, [api_match(99, final=(0, 0))])
    assert scalar(engine, "SELECT match_id FROM fact_match") == 99


def test_completely_empty_attendance_column_loads(engine):
    load(engine, [api_match(1, numberOfViewers=None, location=None)])
    assert scalar(engine, "SELECT COUNT(*) FROM fact_match WHERE attendance IS NULL") == 1


def test_late_goal_that_changes_the_result(engine):
    load(engine, [api_match(1, final=(2, 1), goals=[(1, 0, 10, "A"), (1, 1, 86, "B"), (2, 1, 90, "C")]),
                  api_match(2, day=2, home=3, away=4, final=(3, 0), goals=[(1, 0, 10, "A"), (2, 0, 20, "A"), (3, 0, 89, "A")])])
    late = run_query(engine, "7")
    assert late["scorer_name"].tolist() == ["B", "C"]


def test_unbeaten_run(engine):
    scores = [(1, 0), (0, 0), (2, 1), (0, 1), (1, 0)]  # team 1: W D W L W -> longest run 3
    load(engine, [api_match(i, day=i, home=1, away=i + 1, final=s) for i, s in enumerate(scores, start=1)])
    runs = run_query(engine, "13").set_index("team_name")
    assert runs.loc["Team 1", "unbeaten_matches"] == 3


def test_validation_finds_and_explains_a_difference(engine, small_season):
    load(engine, small_season)
    official = flatten_table([{"teamInfoId": 1, "points": 8}, {"teamInfoId": 2, "points": 7}], "bl1", 2024)
    assert build_validation(engine, official) == 1
    row = run_query(engine, "11a").iloc[0]
    assert (row["team_name"], row["points_diff"]) == ("Team 2", -1)
    assert "4 of 34" in row["reason"]


def test_failed_error_rule_stops_the_run(engine):
    load(engine, [api_match(1)])
    with engine.begin() as conn:  # title chance of 40 % for the only team
        conn.execute(text("INSERT INTO sim_results VALUES ('bl1', 2024, 1, 1, 50, 0.4, 1, 1, 100, now())"))
    with pytest.raises(DataQualityError, match="title chances"):
        run_step(engine, "quality_checks", lambda step: run_checks(engine, step.run_id))
    assert scalar(engine, "SELECT COUNT(*) FROM etl_run_log WHERE status = 'FAILED'") == 1
    assert scalar(engine, "SELECT COUNT(*) FROM dq_results") >= 12


def test_failed_step_is_retried_three_times(engine):
    calls = []

    def broken(step):
        calls.append(1)
        raise ValueError("no luck")

    with pytest.raises(ValueError):
        run_step(engine, "broken", broken, wait=0)
    assert len(calls) == 3
    assert scalar(engine, "SELECT COUNT(*) FROM etl_run_log WHERE error_message LIKE '%no luck%'") == 3


def test_all_18_questions_have_a_query():
    numbers = {int("".join(c for c in number if c.isdigit())) for number in read_queries()}
    assert numbers == set(range(1, 19))
