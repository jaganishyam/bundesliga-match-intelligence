"""Upsert helper from the project brief, with two additions.

1. It accepts an open connection, so several tables can share one transaction.
2. Staging columns are cast to the target type. Without that a column that is
   completely empty (attendance in some seasons) arrives as TEXT and fails.
"""
from sqlalchemy import text


def _column_types(conn, table):
    rows = conn.execute(
        text("""
            SELECT attname, format_type(atttypid, atttypmod)
            FROM pg_attribute
            WHERE attrelid = CAST(:t AS regclass) AND attnum > 0 AND NOT attisdropped
        """),
        {"t": table},
    )
    return dict(rows.all())


def upsert_conn(conn, df, table, key_cols):
    """Load a DataFrame into `table` without creating duplicates, inside an open transaction."""
    if df.empty:
        return 0
    stage = f"stg_{table}"
    df.to_sql(stage, conn, if_exists="replace", index=False, method="multi", chunksize=1000)

    cols = list(df.columns)
    types = _column_types(conn, table)
    update_cols = [c for c in cols if c not in key_cols]
    if update_cols:
        action = "DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)
    else:
        action = "DO NOTHING"
    conn.execute(text(f"""
        INSERT INTO {table} ({", ".join(cols)})
        SELECT {", ".join(f"CAST({c} AS {types[c]})" for c in cols)} FROM {stage}
        ON CONFLICT ({", ".join(key_cols)}) {action}
    """))
    conn.execute(text(f"DROP TABLE {stage}"))
    return len(df)


def upsert(engine, df, table, key_cols):
    """Same as upsert_conn, but opens its own transaction."""
    with engine.begin() as conn:
        return upsert_conn(conn, df, table, key_cols)
