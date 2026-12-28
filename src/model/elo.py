"""Elo ratings for both leagues.

How it works
- Each league is its own rating pool with an average of 1500.
- The first season starts with everybody at 1500.
- A promoted or relegated team enters its new league at the league average (1500).
- Three teams leave and three average teams come in, so without a correction the
  pool would drift up a little every summer. Before a season starts all teams that
  stayed are shifted by the same number to bring them back to 1500 on average.
  Differences between teams do not change, so no prediction changes either.
- The rating is updated after each match in kickoff order. Bigger wins move it more.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

START = 1500.0


@dataclass(frozen=True)
class EloParams:
    k: float
    home_bonus: float


def expected_home(rating_home, rating_away, home_bonus):
    """Expected score (win = 1, draw = 0.5) of the home team."""
    return 1 / (1 + 10 ** (-(rating_home + home_bonus - rating_away) / 400))


def goal_multiplier(goal_diff):
    """1 for a draw or one goal, 1.5 for two goals, then slowly growing (World Football Elo)."""
    goal_diff = abs(goal_diff)
    if goal_diff <= 1:
        return 1.0
    if goal_diff == 2:
        return 1.5
    return (11 + goal_diff) / 8


def season_start(ratings, members):
    """Ratings of one league pool at the start of a season."""
    stayed = {team: ratings[team] for team in members if team in ratings}
    shift = START - (sum(stayed.values()) / len(stayed)) if stayed else 0.0
    return {team: stayed[team] + shift if team in stayed else START for team in members}


def compute_elo(matches, params):
    """Rating of both teams before and after every match.

    matches needs match_id, league_shortcut, season_start_year, kickoff_utc,
    home_team_id, away_team_id, home_goals_ft, away_goals_ft and must only hold
    played matches. The rating before a match is stored before the result is read,
    so a match can never influence its own prediction.
    """
    matches = matches.sort_values(["kickoff_utc", "match_id"])
    members = {
        key: set(group["home_team_id"]) | set(group["away_team_id"])
        for key, group in matches.groupby(["league_shortcut", "season_start_year"])
    }
    pools, current_season, rows = {}, {}, []

    for m in matches[["match_id", "league_shortcut", "season_start_year", "home_team_id",
                      "away_team_id", "home_goals_ft", "away_goals_ft"]].itertuples(index=False, name=None):
        match_id, league, season, home, away, home_goals, away_goals = m
        if current_season.get(league) != season:
            pools[league] = season_start(pools.get(league, {}), members[(league, season)])
            current_season[league] = season
        pool = pools[league]

        before_home, before_away = pool[home], pool[away]
        result = 1.0 if home_goals > away_goals else 0.5 if home_goals == away_goals else 0.0
        k = params.k * goal_multiplier(home_goals - away_goals)
        change = k * (result - expected_home(before_home, before_away, params.home_bonus))
        pool[home], pool[away] = before_home + change, before_away - change
        rows.append((match_id, before_home, before_away, pool[home], pool[away], k))

    return pd.DataFrame(rows, columns=["match_id", "home_before", "away_before", "home_after", "away_after", "k_factor"])


def to_rating_table(matches, elo):
    """Two rows per match for the elo_rating table."""
    merged = matches[["match_id", "home_team_id", "away_team_id"]].merge(elo, on="match_id")
    sides = [
        merged[["match_id", f"{side}_team_id", f"{side}_before", f"{side}_after", "k_factor"]]
        .set_axis(["match_id", "team_id", "rating_before", "rating_after", "k_factor"], axis=1)
        for side in ("home", "away")
    ]
    return pd.concat(sides, ignore_index=True)[["team_id", "match_id", "rating_before", "rating_after", "k_factor"]]


def rating_gap(home_before, away_before, home_bonus):
    """Rating difference including home advantage, in units of 400 points."""
    return (np.asarray(home_before) + home_bonus - np.asarray(away_before)) / 400
