"""Reads matches from PostgreSQL, runs the model and stores ratings, predictions and simulations."""
import logging

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.config import N_SIMS, RANDOM_SEED, TEST_SEASONS
from src.load.upsert import upsert, upsert_conn
from src.model.backtest import calibration_table, predict_matches, score_models
from src.model.elo import EloParams, compute_elo, to_rating_table
from src.model.fit import fit_parameters
from src.model.simulate import latest_matchday, simulate_matchday

log = logging.getLogger("model")


def read_matches(engine, played_only=True):
    query = """SELECT match_id, league_shortcut, season_start_year, matchday, kickoff_utc,
                      home_team_id, away_team_id, home_goals_ft, away_goals_ft, is_finished
               FROM fact_match"""
    if played_only:
        query += " WHERE is_finished AND home_goals_ft IS NOT NULL"
    df = pd.read_sql(query + " ORDER BY kickoff_utc, match_id", engine)
    df["kickoff_utc"] = pd.to_datetime(df["kickoff_utc"], utc=True)
    return df


def read_params(engine):
    return dict(pd.read_sql("SELECT param_name, param_value FROM model_param", engine).itertuples(index=False, name=None))


def update_elo(engine, refit):
    """Fit (full run only), rate every match, predict and score. Returns rows written."""
    matches = read_matches(engine)
    params = {} if refit else read_params(engine)
    if not params:
        fitted = fit_parameters(matches)
        table = pd.DataFrame([(k, v, d) for k, (v, d) in fitted.items()], columns=["param_name", "param_value", "description"])
        upsert(engine, table, "model_param", ["param_name"])
        params = read_params(engine)

    elo = compute_elo(matches, EloParams(params["elo_k"], params["elo_home_bonus"]))
    ratings = to_rating_table(matches, elo).round(2)
    predictions = predict_matches(matches, elo, params)

    with engine.begin() as conn:
        rows = upsert_conn(conn, ratings, "elo_rating", ["team_id", "match_id"])
        rows += upsert_conn(conn, predictions, "match_prediction", ["match_id", "model_name"])
        conn.execute(text("DELETE FROM model_metric"))
        conn.execute(text("DELETE FROM model_calibration"))
        if (predictions["dataset"] == "test").any():
            upsert_conn(conn, score_models(matches, predictions), "model_metric",
                        ["model_name", "league_shortcut", "season_start_year"])
            upsert_conn(conn, calibration_table(matches, predictions), "model_calibration", ["model_name", "outcome", "bucket"])
    return rows


def run_simulations(engine, only=None, n_sims=N_SIMS):
    """Simulate every matchday of the test seasons.

    only: set of (league, season) to refresh. Then just the latest matchday is
    simulated again, plus any matchday that has no result yet.
    """
    matches = read_matches(engine, played_only=False)
    params = read_params(engine)
    history = pd.read_sql(
        """SELECT m.league_shortcut, m.season_start_year, m.kickoff_utc, e.team_id, e.rating_after::FLOAT AS rating_after
           FROM elo_rating e JOIN fact_match m USING (match_id) ORDER BY m.kickoff_utc, m.match_id""", engine)
    history["kickoff_utc"] = pd.to_datetime(history["kickoff_utc"], utc=True)
    existing = set(pd.read_sql("SELECT DISTINCT league_shortcut, season_start_year, as_of_matchday FROM sim_results",
                               engine).itertuples(index=False, name=None))
    parts = []
    for (league, year), season in matches.groupby(["league_shortcut", "season_start_year"]):
        if year not in TEST_SEASONS:
            continue
        latest = latest_matchday(season)
        for matchday in range(0, latest + 1):
            is_new = (league, year, matchday) not in existing
            is_latest = only is not None and (league, year) in only and matchday == latest
            if only is not None and not (is_new or is_latest):
                continue
            # own seed per simulation, so a single matchday can be repeated exactly
            rng = np.random.default_rng([RANDOM_SEED, int(year), len(league) + ord(league[-1]), matchday])
            parts.append(simulate_matchday(season, history, params, matchday, n_sims, rng))
        log.info("simulated %s %s", league, year)
    if not parts:
        return 0
    return upsert(engine, pd.concat(parts, ignore_index=True), "sim_results",
                  ["league_shortcut", "season_start_year", "as_of_matchday", "team_id"])
