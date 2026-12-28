"""Writes every pipeline step to etl_run_log and retries steps that fail."""
import logging
import time

from sqlalchemy import text

log = logging.getLogger("pipeline")


class DataQualityError(RuntimeError):
    """An ERROR rule failed. Retrying cannot fix this, so the run stops."""


class StepLog:
    """Holds the numbers a step wants to report."""

    def __init__(self, run_id):
        self.run_id = run_id
        self.rows_extracted = None
        self.rows_loaded = None
        self.watermark = None


def _start(engine, name):
    with engine.begin() as conn:
        return conn.execute(
            text("INSERT INTO etl_run_log (pipeline_step, status) VALUES (:n, 'RUNNING') RETURNING run_id"),
            {"n": name},
        ).scalar()


def _finish(engine, step, status, error=None):
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE etl_run_log
                SET finished_at = now(), status = :status, rows_extracted = :ext,
                    rows_loaded = :loaded, watermark = :wm, error_message = :err
                WHERE run_id = :id
            """),
            {"status": status, "ext": step.rows_extracted, "loaded": step.rows_loaded,
             "wm": step.watermark, "err": error, "id": step.run_id},
        )


def run_step(engine, name, func, *args, retries=3, wait=2, **kwargs):
    """Run func(step, ...) with logging. Each attempt gets its own row in the log."""
    for attempt in range(1, retries + 1):
        step = StepLog(_start(engine, name))
        started = time.perf_counter()
        try:
            result = func(step, *args, **kwargs)
        except DataQualityError as error:
            _finish(engine, step, "FAILED", str(error)[:2000])
            raise
        except Exception as error:
            _finish(engine, step, "FAILED", f"{type(error).__name__}: {error}"[:2000])
            log.warning("%s failed (attempt %s of %s): %s", name, attempt, retries, error)
            if attempt == retries:
                raise
            time.sleep(wait * attempt)
        else:
            _finish(engine, step, "SUCCESS")
            log.info("%-18s done in %5.1fs  rows=%s", name, time.perf_counter() - started, step.rows_loaded)
            return result
