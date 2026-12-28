"""Database engine and a small helper to run .sql files."""
from sqlalchemy import create_engine

from src.config import DATABASE_URL, SQL_DIR


def get_engine(url=None):
    """SQLAlchemy engine for the project database."""
    return create_engine(url or DATABASE_URL, pool_pre_ping=True)


def run_sql_file(engine, filename):
    """Run a whole .sql file in one transaction."""
    script = (SQL_DIR / filename).read_text(encoding="utf-8")
    with engine.begin() as conn:
        # exec_driver_sql with no parameters, so % and : in the file stay as they are
        conn.exec_driver_sql(script)
