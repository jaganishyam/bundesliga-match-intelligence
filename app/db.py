"""Database access for the app. SQL only, the API is never called from here.

Uses PostgreSQL when DATABASE_URL is set and reachable. Otherwise it reads the
snapshot data/bundesliga.db that the pipeline writes.
"""
import io
import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "bundesliga.db"
load_dotenv(ROOT / ".env")


def _database_url():
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    try:
        return st.secrets.get("DATABASE_URL")
    except Exception:  # no secrets file
        return None


def _version():
    """Changes when the snapshot file is replaced, so the app drops its old connection and results."""
    if not SNAPSHOT.exists():
        return None
    info = SNAPSHOT.stat()
    return info.st_mtime_ns, info.st_size


def get_source():
    """(engine, name of the source)."""
    return _connect(_version())


@st.cache_resource(max_entries=1)
def _connect(version):
    url = _database_url()
    if url:
        try:
            engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
            with engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM mart_league_table LIMIT 1"))
            return engine, "PostgreSQL"
        except Exception:
            pass  # fall through to the snapshot
    if SNAPSHOT.exists():
        # read only, so it also works on a host with a locked file system
        return create_engine(f"sqlite:///file:{SNAPSHOT.as_posix()}?mode=ro&immutable=1&uri=true"), "Snapshot file"
    return None, None


def query(sql, **params):
    """Run a query and return a DataFrame. Same SQL for PostgreSQL and the snapshot."""
    return _query(_version(), sql, params)


@st.cache_data(ttl=3600, max_entries=500, show_spinner=False)
def _query(version, sql, params):
    engine, _ = get_source()
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn, params=params)
    for column in df.columns:
        if column.endswith(("_utc", "_at")):
            df[column] = pd.to_datetime(df[column], utc=True, format="ISO8601")
    return df


def params():
    return query("SELECT param_name, param_value FROM model_param").set_index("param_name")["param_value"].to_dict()


def answer(number):
    """(title, note, sql, result) of one query from 03_analysis_queries.sql."""
    row = query("SELECT * FROM analysis_result WHERE query_no = :no", no=number).iloc[0]
    return row["title"], row["note"], row["sql_text"], pd.read_json(io.StringIO(row["result_json"]), orient="split", convert_dates=False)


def source_note():
    note = query("SELECT meta_value FROM app_meta WHERE meta_key = 'source_note'")
    return note["meta_value"].iloc[0] if len(note) and note["meta_value"].iloc[0] else None
