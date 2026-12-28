"""Predictions for every match and an honest score on the seasons the model never saw."""
import numpy as np
import pandas as pd

from src.config import TRAIN_SEASONS
from src.model.elo import rating_gap
from src.model.fit import result_index
from src.model.probabilities import goal_means, outcome_probs, poisson_outcomes

OUTCOMES = ["home", "draw", "away"]


def brier_score(probs, results):
    """Multi-class Brier score. 0 is perfect, 0.667 is guessing one third each."""
    hits = np.eye(3)[results]
    return float(((probs - hits) ** 2).sum(axis=1).mean())


def predict_matches(matches, elo, p):
    """Long table with home, draw and away probabilities of all three models."""
    df = matches.merge(elo, on="match_id")
    gap = rating_gap(df["home_before"], df["away_before"], p["elo_home_bonus"])
    base = df["league_shortcut"].map(lambda lg: p[f"goal_base_{lg}"]).to_numpy()
    probs = {
        "elo": outcome_probs(gap, p["outcome_slope"], p["outcome_draw_width"]),
        "poisson": poisson_outcomes(*goal_means(gap, base, p["goal_slope"])),
        "baseline": np.array([[p[f"baseline_{o}_{lg}"] for o in OUTCOMES] for lg in df["league_shortcut"]]),
    }
    dataset = np.where(df["season_start_year"].isin(TRAIN_SEASONS), "train", "test")
    parts = []
    for model, values in probs.items():
        part = pd.DataFrame(np.round(values, 5), columns=["p_home", "p_draw", "p_away"])
        part.insert(0, "match_id", df["match_id"].to_numpy())
        part.insert(1, "model_name", model)
        part.insert(2, "dataset", dataset)
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def score_models(matches, predictions):
    """Brier score and log loss on the test seasons, in total and per league and season."""
    test = _with_results(matches, predictions)
    rows = []

    def add(model, league, season, group):
        probs, results = group[["p_home", "p_draw", "p_away"]].to_numpy(), group["result"].to_numpy()
        picked = np.clip(probs[np.arange(len(results)), results], 1e-12, 1)
        rows.append((model, league, season, len(group), brier_score(probs, results), float(-np.log(picked).mean())))

    for model, group in test.groupby("model_name"):
        add(model, "all", 0, group)
        for league, part in group.groupby("league_shortcut"):
            add(model, league, 0, part)
        for season, part in group.groupby("season_start_year"):
            add(model, "all", season, part)
        for (league, season), part in group.groupby(["league_shortcut", "season_start_year"]):
            add(model, league, season, part)
    return pd.DataFrame(rows, columns=["model_name", "league_shortcut", "season_start_year", "n_matches", "brier_score", "log_loss"])


def calibration_table(matches, predictions):
    """Predicted probability buckets (0-10 %, 10-20 % ...) against what really happened."""
    test = _with_results(matches, predictions)
    long = pd.concat(
        [test[["model_name"]].assign(outcome=name, p=test[f"p_{name}"].astype(float), hit=(test["result"] == i).astype(float))
         for i, name in enumerate(OUTCOMES)])
    long = pd.concat([long, long.assign(outcome="all")])
    long["bucket"] = np.minimum((long["p"] * 10).astype(int), 9)
    return (long.groupby(["model_name", "outcome", "bucket"], as_index=False)
            .agg(n_predictions=("p", "size"), mean_predicted=("p", "mean"), observed_share=("hit", "mean")))


def _with_results(matches, predictions):
    test = predictions[predictions["dataset"] == "test"].merge(
        matches[["match_id", "league_shortcut", "season_start_year", "home_goals_ft", "away_goals_ft"]], on="match_id")
    test["result"] = result_index(test["home_goals_ft"].to_numpy(), test["away_goals_ft"].to_numpy())
    return test
