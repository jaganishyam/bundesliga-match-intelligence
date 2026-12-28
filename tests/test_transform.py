from datetime import datetime, timezone

import pytest

from src.transform.flatten import clean_scorer, flatten_goals, flatten_match, flatten_seasons, get_score, to_utc
from src.transform.schemas import validate
from tests.conftest import api_match


def test_final_score_is_found_by_type_not_by_position():
    match = api_match(final=(3, 2), halftime=(0, 2))
    assert get_score(match, 2) == (3, 2)
    match["matchResults"].reverse()
    assert get_score(match, 2) == (3, 2)
    assert get_score(match, 1) == (0, 2)


def test_score_is_found_by_name_when_the_type_is_zero():
    """All results of bl2 2010/11 look like this."""
    match = api_match(final=(3, 2), halftime=(1, 1))
    for result in match["matchResults"]:
        result["resultTypeID"] = 0
    assert get_score(match, 2) == (3, 2)
    assert get_score(match, 1) == (1, 1)


def test_second_team_id_becomes_the_main_one():
    row = flatten_match(api_match(home=123, away=40), "bl1", 2011)
    assert row["home_team_id"] == 175


def test_missing_values_keep_the_match():
    row = flatten_match(api_match(halftime=None, location=None, numberOfViewers=None), "bl1", 2024)
    assert row["home_goals_ft"] == 2
    assert row["home_goals_ht"] is None and row["attendance"] is None and row["venue_id"] is None


def test_last_update_is_german_time():
    assert to_utc("2024-08-24T11:29:10.647", local=True) == datetime(2024, 8, 24, 9, 29, 10, tzinfo=timezone.utc)
    assert to_utc("2024-01-10T12:00:00", local=True).hour == 11
    assert to_utc("2024-01-10T12:00:00.1234567", local=True).hour == 11
    assert to_utc("2024-08-23T18:30:00Z").hour == 18


@pytest.mark.parametrize("raw, clean", [(" T. Müller", "T. Müller"), ("Gomez,  Mario", "Mario Gomez"), ("", None), (None, None)])
def test_scorer_names_are_cleaned(raw, clean):
    assert clean_scorer(raw) == clean


def test_goals_are_flattened():
    goals = flatten_goals(api_match(goals=[(1, 0, 12, "A. One"), (1, 1, None, "")]))
    assert [g["score_away_after"] for g in goals] == [0, 1]
    assert goals[1]["minute"] is None and goals[1]["scorer_name"] is None


def test_rejected_rows_are_reported():
    raw = [
        api_match(1),
        api_match(2, day=3, home=2, away=1, group={"groupName": "Relegation", "groupOrderID": 35}),
        api_match(3, day=4, home=3, away=3),
        api_match(4, day=2, lastUpdateDateTime="2024-08-20T18:00:00"),  # same fixture as match 1, edited later
    ]
    tables = validate(flatten_seasons({("bl1", 2024): raw}))
    assert tables["fact_match"]["match_id"].tolist() == [4]
    assert set(tables["etl_reject"]["record_id"]) == {1, 2, 3}


def test_wrong_year_is_repaired_and_reported():
    raw = [api_match(1), api_match(2, home=3, away=4), api_match(3, home=5, away=6, matchDateTimeUTC="2031-08-01T13:30:00Z")]
    tables = flatten_seasons({("bl1", 2024): raw})
    assert tables["fact_match"]["kickoff_utc"].dt.year.tolist() == [2024, 2024, 2024]
    assert tables["etl_reject"][["record_type", "record_id"]].values.tolist() == [["repair", 3]]


def test_impossible_attendance_is_removed_and_reported():
    tables = flatten_seasons({("bl1", 2024): [api_match(1, numberOfViewers=450000)]})
    assert tables["fact_match"]["attendance"].isna().all()
    assert "450000" in tables["etl_reject"]["reason"].iloc[0]


def test_dimensions_use_the_latest_name():
    old = api_match(1, season=2010, team1={"teamId": 1, "teamName": "Old Name"})
    new = api_match(2, season=2024, team1={"teamId": 1, "teamName": "New Name"})
    teams = flatten_seasons({("bl1", 2010): [old], ("bl1", 2024): [new]})["dim_team"].set_index("team_id")
    assert teams.loc[1, "team_name"] == "New Name"
