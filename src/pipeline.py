"""One command for everything.

    python -m src.pipeline                      full rebuild, downloads only missing raw files
    python -m src.pipeline --mode incremental   only running seasons and changed matchdays
    python -m src.pipeline --refresh            full rebuild with a fresh download of everything
    python -m src.pipeline --offline            rebuild from data/raw without calling the API
"""
import argparse
import logging
import sys

import pandas as pd

from src.analysis import save_answers
from src.benchmark import run_benchmark
from src.config import LAST_SEASON, LEAGUES, N_SIMS, RAW_DIR, SEASONS
from src.db import get_engine, run_sql_file
from src.extract.openligadb import extract_full, extract_incremental, read_json, season_file, table_file
from src.load.loader import load_dimensions, load_goals, load_matches, load_rejects, set_meta
from src.model.run import run_simulations, update_elo
from src.quality.checks import run_checks
from src.quality.validation import build_validation
from src.report import write_report
from src.run_log import DataQualityError, run_step
from src.snapshot import export_snapshot
from src.transform.flatten import flatten_seasons, flatten_table
from src.transform.schemas import validate

log = logging.getLogger("pipeline")

ALL_SEASONS = [(league, season) for league in LEAGUES for season in SEASONS]


def extract(step, mode, refresh, offline):
    """Returns the league-seasons that have to be loaded."""
    if mode == "incremental" and not offline:
        changed, missing = extract_incremental()
    else:
        missing = extract_full(refresh=refresh, offline=offline)
        changed = set(ALL_SEASONS)
    if missing:
        log.warning("Not available, please check: %s", ", ".join(missing))
    on_disk = {key for key in ALL_SEASONS if season_file(*key).exists()}
    if not on_disk:
        raise FileNotFoundError(f"No raw season files in {RAW_DIR}. Run without --offline to download them.")
    step.rows_extracted = len(changed & on_disk)
    step.watermark = "missing: " + ", ".join(missing) if missing else None
    return sorted(changed & on_disk)


def transform(step, seasons):
    raw = {key: read_json(season_file(*key)) for key in seasons}
    step.rows_extracted = sum(len(matches) for matches in raw.values())
    tables = validate(flatten_seasons(raw))
    official = [flatten_table(read_json(table_file(*key)), *key) for key in ALL_SEASONS if table_file(*key).exists()]
    tables["official"] = pd.concat(official, ignore_index=True) if official else flatten_table([], None, None)
    return tables


def load(step, tables):
    engine = step.engine
    step.rows_loaded = (
        load_dimensions(engine, tables)
        + load_matches(engine, tables["fact_match"])
        + load_goals(engine, tables["fact_goal"], tables["fact_match"]["match_id"].tolist())
    )
    load_rejects(engine, tables["etl_reject"])
    step.watermark = str(tables["fact_match"]["last_update_utc"].max())


def refresh_marts(step):
    run_sql_file(step.engine, "04_marts.sql")
    run_benchmark(step.engine)
    step.rows_loaded = save_answers(step.engine)


def publish(step):
    """Snapshot for the app and the report with the current numbers."""
    note = RAW_DIR / "SOURCE_NOTE.txt"
    set_meta(step.engine, "source_note", note.read_text(encoding="utf-8").strip() if note.exists() else "")
    write_report(step.engine)
    step.rows_loaded = export_snapshot(step.engine)


def run_pipeline(mode="full", refresh=False, offline=False, n_sims=N_SIMS, engine=None):
    """All steps in order. Any failed ERROR rule stops the run before the marts are rebuilt."""
    engine = engine or get_engine()
    run_sql_file(engine, "01_schema.sql")  # before the first log entry, the log table lives here
    run_sql_file(engine, "02_indexes.sql")

    def do(name, func, *args, **kwargs):
        def with_engine(step):
            step.engine = engine
            return func(step, *args, **kwargs)
        return run_step(engine, name, with_engine)

    seasons = do("extract", extract, mode, refresh, offline)
    if seasons:
        tables = do("transform", transform, seasons)
        do("load", load, tables)
        do("validate_table", lambda step: _count(step, build_validation(engine, tables["official"])))
    else:
        log.info("Nothing changed since the last run")

    is_full = mode == "full"
    do("update_elo", lambda step: _count(step, update_elo(engine, refit=is_full)))
    do("simulate", lambda step: _count(step, run_simulations(engine, None if is_full else set(seasons), n_sims)))
    do("quality_checks", lambda step: _count(step, run_checks(engine, step.run_id)))
    do("refresh_marts", refresh_marts)
    do("publish", publish)


def _count(step, rows):
    step.rows_loaded = rows


def main():
    parser = argparse.ArgumentParser(description=f"Bundesliga pipeline, seasons 2010 to {LAST_SEASON}")
    parser.add_argument("--mode", choices=["full", "incremental"], default="full")
    parser.add_argument("--refresh", action="store_true", help="download all raw files again")
    parser.add_argument("--offline", action="store_true", help="use data/raw only, never call the API")
    parser.add_argument("--sims", type=int, default=N_SIMS, help="simulations per matchday")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    try:
        run_pipeline(args.mode, args.refresh, args.offline, args.sims)
    except DataQualityError as error:
        sys.exit(f"Stopped by a data-quality rule: {error}")
    except Exception as error:
        logging.getLogger("pipeline").exception("Pipeline stopped")
        sys.exit(f"Pipeline stopped: {error}")


if __name__ == "__main__":
    main()
