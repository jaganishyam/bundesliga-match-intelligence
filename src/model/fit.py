"""Fits all model parameters on the training seasons only."""
import logging

import numpy as np
from scipy.optimize import minimize

from src.config import TRAIN_SEASONS
from src.model.elo import EloParams, compute_elo, rating_gap
from src.model.probabilities import goal_means, outcome_probs

log = logging.getLogger("model")


def result_index(home_goals, away_goals):
    """0 = home win, 1 = draw, 2 = away win."""
    return np.where(home_goals > away_goals, 0, np.where(home_goals == away_goals, 1, 2))


def log_loss(probs, results):
    return -np.log(np.clip(probs[np.arange(len(results)), results], 1e-12, 1)).mean()


def _fit_outcome(gap, results):
    """Best slope and draw width for a given set of gaps."""
    best = minimize(lambda p: log_loss(outcome_probs(gap, p[0], abs(p[1]) + 1e-6), results), x0=[2.0, 0.6], method="Nelder-Mead",
                    options={"xatol": 1e-4, "fatol": 1e-8})
    return best.x[0], abs(best.x[1]), best.fun


def fit_parameters(matches):
    """K and home bonus first (outer search), then the goal model on top.

    The first season is played with everybody at 1500 and says little about the
    parameters, so it updates the ratings but does not count in the loss.
    """
    train = matches[matches["season_start_year"].isin(TRAIN_SEASONS)].sort_values(["kickoff_utc", "match_id"])
    if train.empty:
        raise ValueError("No matches from the training seasons, cannot fit the model")
    scored = (train["season_start_year"] > TRAIN_SEASONS[0]).to_numpy()
    results = result_index(train["home_goals_ft"].to_numpy(), train["away_goals_ft"].to_numpy())

    def gaps(k, bonus):
        elo = compute_elo(train, EloParams(k, bonus))
        return rating_gap(elo["home_before"], elo["away_before"], bonus)

    def loss(p):
        if not (1 <= p[0] <= 80 and 0 <= p[1] <= 200):
            return 10.0
        return _fit_outcome(gaps(*p)[scored], results[scored])[2]

    best = minimize(loss, x0=[20.0, 60.0], method="Nelder-Mead", options={"xatol": 0.05, "fatol": 1e-7, "maxiter": 120})
    k, bonus = best.x
    gap = gaps(k, bonus)
    slope, width, train_loss = _fit_outcome(gap[scored], results[scored])
    log.info("Fitted on %s-%s: K=%.1f, home bonus=%.0f, log loss=%.4f",
             train["season_start_year"].min(), train["season_start_year"].max(), k, bonus, train_loss)

    params = {
        "elo_k": (k, "Elo K-factor"),
        "elo_home_bonus": (bonus, "Home advantage in rating points"),
        "outcome_slope": (slope, "Ordered logit: effect of the rating gap"),
        "outcome_draw_width": (width, "Ordered logit: width of the draw zone"),
    }
    params.update(_fit_goals(train[scored], gap[scored]))
    for league, group in train.groupby("league_shortcut"):
        shares = np.bincount(result_index(group["home_goals_ft"].to_numpy(), group["away_goals_ft"].to_numpy()), minlength=3) / len(group)
        for name, share in zip(("home", "draw", "away"), shares):
            params[f"baseline_{name}_{league}"] = (share, f"Share of {name} results in the training seasons, {league}")
    return params


def _fit_goals(train, gap):
    """Poisson regression: one goal level per league, one common slope."""
    leagues = sorted(train["league_shortcut"].unique())
    which = train["league_shortcut"].map({lg: i for i, lg in enumerate(leagues)}).to_numpy()
    home, away = train["home_goals_ft"].to_numpy(float), train["away_goals_ft"].to_numpy(float)

    def loss(p):
        mean_home, mean_away = goal_means(gap, p[which], p[-1])
        return (mean_home - home * np.log(mean_home) + mean_away - away * np.log(mean_away)).mean()

    best = minimize(loss, x0=[0.3] * len(leagues) + [0.5], method="BFGS")
    fitted = {f"goal_base_{lg}": (best.x[i], f"Log of the goals per team between equal teams, {lg}") for i, lg in enumerate(leagues)}
    fitted["goal_slope"] = (best.x[-1], "Poisson: effect of the rating gap on goals")
    return fitted
