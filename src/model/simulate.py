"""Monte Carlo simulation of the rest of a season.

"As of matchday N" means the evening before matchday N+1 starts. A match of an
earlier matchday that was postponed is still open at that point, so it is simulated
like the others. Ratings are the ones known at that moment and stay fixed.
"""
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import MATCHDAYS
from src.model.elo import START, rating_gap, season_start
from src.model.probabilities import goal_means


def cutoff_time(season, matchday):
    """Moment before the next matchday kicks off. None after the last matchday."""
    if matchday >= MATCHDAYS:
        return None
    following = season.loc[season["matchday"] == matchday + 1, "kickoff_utc"]
    if matchday > 0:
        # ignore a game of the next matchday that was brought forward
        usual = season.loc[season["matchday"] == matchday, "kickoff_utc"].median()
        following = following[following > usual]
    return following.min() if len(following) else None


def simulate(points, goal_diff, goals_for, home, away, mean_home, mean_away, n_sims, rng):
    """Play the open fixtures n_sims times, all at once.

    points, goal_diff, goals_for: current table, one entry per team.
    home, away: position of the teams of every open fixture in those arrays.
    Returns final points and final rank (1 = first), both with shape (n_sims, teams).
    """
    n_teams, n_open = len(points), len(home)
    # One column per team, one row per fixture: turns sums over fixtures into a matrix product.
    is_home, is_away = np.zeros((n_open, n_teams)), np.zeros((n_open, n_teams))
    is_home[np.arange(n_open), home] = 1
    is_away[np.arange(n_open), away] = 1

    home_goals = rng.poisson(mean_home, size=(n_sims, n_open)).astype(float)
    away_goals = rng.poisson(mean_away, size=(n_sims, n_open)).astype(float)
    draw = home_goals == away_goals
    home_points = np.where(draw, 1.0, 3.0 * (home_goals > away_goals))
    away_points = np.where(draw, 1.0, 3.0 * (home_goals < away_goals))

    final_points = points + home_points @ is_home + away_points @ is_away
    final_for = goals_for + home_goals @ is_home + away_goals @ is_away
    final_diff = goal_diff + (home_goals - away_goals) @ (is_home - is_away)

    # Points, then goal difference, then goals scored, then a coin flip.
    order = final_points * 1e7 + final_diff * 1e3 + final_for + rng.random(final_points.shape) * 0.5
    rank = np.empty_like(order, dtype=int)
    np.put_along_axis(rank, np.argsort(-order, axis=1), np.arange(1, n_teams + 1)[None, :], axis=1)
    return final_points, rank


def ratings_at(history, league, season, teams, cutoff):
    """Latest rating of every team in this league before the cutoff.

    history: league_shortcut, season_start_year, kickoff_utc, team_id, rating_after, sorted by kickoff.
    """
    pool = history[history["league_shortcut"] == league]
    now = pool[pool["season_start_year"] == season]
    if cutoff is not None:
        now = now[now["kickoff_utc"] < cutoff]
    ratings = now.groupby("team_id")["rating_after"].last().to_dict()
    if len(ratings) < len(teams):
        last = pool[pool["season_start_year"] == season - 1].groupby("team_id")["rating_after"].last().to_dict()
        ratings = {**season_start(last, teams), **ratings}
    return np.array([ratings.get(team, START) for team in teams])


def simulate_matchday(season, history, params, matchday, n_sims, rng):
    """sim_results rows for one league-season as of one matchday."""
    league, year = season["league_shortcut"].iloc[0], int(season["season_start_year"].iloc[0])
    teams = sorted(set(season["home_team_id"]) | set(season["away_team_id"]))
    index = {team: i for i, team in enumerate(teams)}
    cutoff = cutoff_time(season, matchday)

    played = season["is_finished"] & season["home_goals_ft"].notna()
    if cutoff is not None:
        played &= season["kickoff_utc"] < cutoff
    done, still_open = season[played], season[~played]

    points, goal_diff, goals_for = np.zeros(len(teams)), np.zeros(len(teams)), np.zeros(len(teams))
    if len(done):
        h, a = done["home_team_id"].map(index).to_numpy(), done["away_team_id"].map(index).to_numpy()
        hg, ag = done["home_goals_ft"].to_numpy(float), done["away_goals_ft"].to_numpy(float)
        np.add.at(points, h, np.where(hg > ag, 3, np.where(hg == ag, 1, 0)))
        np.add.at(points, a, np.where(ag > hg, 3, np.where(hg == ag, 1, 0)))
        np.add.at(goal_diff, h, hg - ag)
        np.add.at(goal_diff, a, ag - hg)
        np.add.at(goals_for, h, hg)
        np.add.at(goals_for, a, ag)

    ratings = ratings_at(history, league, year, teams, cutoff)
    h = still_open["home_team_id"].map(index).to_numpy(int)
    a = still_open["away_team_id"].map(index).to_numpy(int)
    gap = rating_gap(ratings[h], ratings[a], params["elo_home_bonus"])
    mean_home, mean_away = goal_means(gap, params[f"goal_base_{league}"], params["goal_slope"])
    final_points, rank = simulate(points, goal_diff, goals_for, h, a, mean_home, mean_away, n_sims, rng)

    return pd.DataFrame({
        "league_shortcut": league,
        "season_start_year": year,
        "as_of_matchday": matchday,
        "team_id": teams,
        "expected_points": final_points.mean(axis=0).round(1),
        "p_title": (rank == 1).mean(axis=0),
        "p_top4": (rank <= 4).mean(axis=0),
        "p_relegation": (rank > len(teams) - 3).mean(axis=0),
        "n_sims": n_sims,
        "run_at": datetime.now(timezone.utc),
    })


def latest_matchday(season):
    """Last matchday with at least half of its matches played."""
    share = season.assign(done=season["is_finished"]).groupby("matchday")["done"].mean()
    played = share[share >= 0.5]
    return int(played.index.max()) if len(played) else 0
