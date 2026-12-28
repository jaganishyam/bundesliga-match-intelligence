"""The questions from the project brief with their SQL and the result."""
import streamlit as st

from db import answer, query
from ui import page_title

page_title("SQL answers", "Eighteen questions, answered in PostgreSQL. The results are saved each time the pipeline runs.")

titles = query("SELECT query_no, title, runtime_ms FROM analysis_result")
titles["order"] = titles["query_no"].str.extract(r"(\d+)").astype(int)
titles = titles.sort_values(["order", "query_no"]).set_index("query_no")
number = st.selectbox("Question", titles.index.tolist(), format_func=lambda n: f"{n}. {titles.loc[n, 'title']}")
title, note, sql, result = answer(number)

if note:
    st.write(note)
if result.empty:
    st.info("No rows. Either nothing matches, or the data for this question is not loaded yet (see Data health).")
else:
    shown = result.rename(columns=lambda c: c.replace("_", " "))
    st.dataframe(shown, hide_index=True, width="stretch", height=min(38 + 35 * len(shown), 560),
                 column_config={"season start year": st.column_config.NumberColumn(format="%d")} if result.dtypes.get("season_start_year") == "int64" else None)
    left, right = st.columns([4, 1])
    left.caption(f"{len(result):,} rows, {titles.loc[number, 'runtime_ms']:.0f} ms in PostgreSQL")
    right.download_button("Download CSV", result.to_csv(index=False).encode("utf-8"), f"query_{number}.csv", "text/csv", width="stretch")
with st.expander("SQL", expanded=True):
    st.code(sql, language="sql")
