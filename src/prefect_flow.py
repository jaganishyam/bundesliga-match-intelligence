"""The same pipeline as a Prefect flow, with one task per stage and 3 retries.

    python -m src.prefect_flow
"""
import argparse

from prefect import flow, task
from prefect.cache_policies import NO_CACHE

from src import pipeline as p
from src.config import N_SIMS
from src.db import get_engine, run_sql_file
from src.model.run import run_simulations, update_elo
from src.quality.checks import run_checks
from src.quality.validation import build_validation
from src.run_log import DataQualityError, run_step


def _retry(task_, run, state):
    """Retry everything except a failed data-quality rule."""
    return not isinstance(state.result(raise_on_failure=False), DataQualityError)


@task(retries=3, retry_delay_seconds=10, retry_condition_fn=_retry, task_run_name="{name}",
      cache_policy=NO_CACHE, persist_result=False)
def stage(name, func):
    """One logged pipeline step. Prefect does the retries here, so run_step tries once."""
    engine = get_engine()

    def with_engine(step):
        step.engine = engine
        return func(step)

    return run_step(engine, name, with_engine, retries=1)


@flow(name="bundesliga-match-intelligence", log_prints=True)
def bundesliga_flow(mode="full", offline=False, n_sims=N_SIMS):
    engine = get_engine()
    run_sql_file(engine, "01_schema.sql")
    run_sql_file(engine, "02_indexes.sql")
    is_full = mode == "full"

    seasons = stage("extract", lambda step: p.extract(step, mode, False, offline))
    if seasons:
        tables = stage("transform", lambda step: p.transform(step, seasons))
        stage("load", lambda step: p.load(step, tables))
        stage("validate_table", lambda step: build_validation(engine, tables["official"]))
    stage("update_elo", lambda step: update_elo(engine, refit=is_full))
    stage("simulate", lambda step: run_simulations(engine, None if is_full else set(seasons), n_sims))
    stage("quality_checks", lambda step: run_checks(engine, step.run_id))
    stage("refresh_marts", p.refresh_marts)
    stage("publish", p.publish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["full", "incremental"], default="full")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    bundesliga_flow(mode=args.mode, offline=args.offline)
