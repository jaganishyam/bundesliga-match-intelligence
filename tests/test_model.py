import numpy as np
import pandas as pd
import pytest

from src.model.backtest import brier_score
from src.model.elo import EloParams, compute_elo, expected_home, goal_multiplier
from src.model.probabilities import goal_means, matrix_to_outcome, outcome_probs, score_matrix
from src.model.simulate import cutoff_time, simulate

PARAMS = EloParams(k=20, home_bonus=60)


def test_no_leakage_result_never_changes_earlier_ratings(results):
    """Change the result of every match, one at a time. Its own and all earlier ratings must stay the same."""
    original = compute_elo(results, PARAMS).set_index("match_id")
    kickoff = results.set_index("match_id")["kickoff_utc"]
    for match_id in results["match_id"]:
        changed = results.copy()
        changed.loc[changed["match_id"] == match_id, ["home_goals_ft", "away_goals_ft"]] = [9, 0]
        new = compute_elo(changed, PARAMS).set_index("match_id")
        known = kickoff.index[kickoff <= kickoff[match_id]]
        pd.testing.assert_frame_equal(new.loc[known, ["home_before", "away_before"]], original.loc[known, ["home_before", "away_before"]])
        assert new.loc[match_id, "home_after"] != original.loc[match_id, "home_after"]


def test_no_leakage_future_matches_can_be_deleted(results):
    full = compute_elo(results, PARAMS)
    first_season = results[results["season_start_year"] == 2010]
    pd.testing.assert_frame_equal(compute_elo(first_season, PARAMS), full.head(len(first_season)))


def test_elo_update_by_hand(results):
    """1500 against 1500, bonus 60: expected 0.5855. A 2:0 win with K 20 and factor 1.5 gives +12.43."""
    first = compute_elo(results, PARAMS).iloc[0]
    assert expected_home(1500, 1500, 60) == pytest.approx(0.5855, abs=1e-4)
    assert first["home_after"] == pytest.approx(1512.43, abs=0.01)
    assert first["home_after"] + first["away_after"] == pytest.approx(3000)


def test_new_team_starts_at_the_league_average(results):
    elo = compute_elo(results, PARAMS).merge(results[["match_id", "season_start_year", "home_team_id", "away_team_id"]], on="match_id")
    second = elo[elo["season_start_year"] == 2011]
    start = {}
    for row in second.itertuples():
        start.setdefault(row.home_team_id, row.home_before)
        start.setdefault(row.away_team_id, row.away_before)
    assert start[5] == 1500
    assert compute_elo(results, PARAMS)["home_before"].notna().all()


def test_goal_multiplier():
    assert [goal_multiplier(d) for d in (0, -1, 2, 3, 5)] == [1, 1, 1.5, 1.75, 2]


def test_probabilities_sum_to_one_and_follow_the_rating():
    probs = outcome_probs([-1, 0, 1], slope=2, draw_width=0.6)
    assert probs.sum(axis=1) == pytest.approx(1)
    assert probs[0, 0] < probs[1, 0] < probs[2, 0]
    assert probs[1, 0] == pytest.approx(probs[1, 2])
    home, away = goal_means(0.5, 0.3, 0.7)
    assert sum(matrix_to_outcome(score_matrix(home, away))) == pytest.approx(1)


def test_brier_score_by_hand():
    # (0.5-1)^2 + 0.3^2 + 0.2^2 = 0.38 and a perfect prediction = 0
    probs = np.array([[0.5, 0.3, 0.2], [0, 0, 1]])
    assert brier_score(probs, np.array([0, 2])) == pytest.approx(0.19)


def test_simulation_ranks_and_points():
    rng = np.random.default_rng(1)
    # Team 0 has a lead nobody can close, teams 1 and 2 are level and play each other.
    points, rank = simulate(np.array([30, 10, 10]), np.zeros(3), np.zeros(3), np.array([1]), np.array([2]),
                            np.array([1.5]), np.array([1.5]), 4000, rng)
    assert (rank[:, 0] == 1).all()
    assert (np.sort(rank, axis=1) == [1, 2, 3]).all()
    assert (rank[:, 1] == 2).mean() == pytest.approx(0.5, abs=0.04)
    assert set(points[:, 1]) <= {10, 11, 13}


def test_postponed_match_does_not_move_the_cutoff():
    day = pd.Timestamp("2024-09-01", tz="UTC")
    season = pd.DataFrame({"matchday": [1, 1, 1, 2, 2], "kickoff_utc": [day, day, day + pd.Timedelta(days=60),
                                                                        day + pd.Timedelta(days=7), day + pd.Timedelta(days=8)]})
    assert cutoff_time(season, 1) == day + pd.Timedelta(days=7)
    assert cutoff_time(season, 34) is None
