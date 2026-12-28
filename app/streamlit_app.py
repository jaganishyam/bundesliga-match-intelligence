"""Bundesliga Match Intelligence. Start page and navigation."""
import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):  # app/ for db and ui, the root for src
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from db import get_source, source_note  # noqa: E402
from ui import CSS, html  # noqa: E402

st.set_page_config(page_title="Bundesliga Match Intelligence", page_icon="⚽", layout="wide")
html(CSS)

engine, source = get_source()
if engine is None:
    st.title("No data yet")
    st.write("Run `python -m src.pipeline` once. It fills PostgreSQL and writes `data/bundesliga.db`, then reload this page.")
    st.stop()

VIEWS = HERE / "views"
navigation = st.navigation({
    "": [st.Page(VIEWS / "home.py", title="Home", icon=":material/stadium:", default=True)],
    "Season": [
        st.Page(VIEWS / "time_machine.py", title="Time machine table", icon=":material/history:"),
        st.Page(VIEWS / "title_race.py", title="Title race", icon=":material/trophy:"),
    ],
    "Teams": [
        st.Page(VIEWS / "team_profile.py", title="Team profile", icon=":material/shield:"),
        st.Page(VIEWS / "match_predictor.py", title="Match predictor", icon=":material/sports_soccer:"),
    ],
    "Analysis": [
        st.Page(VIEWS / "home_advantage.py", title="Home advantage lab", icon=":material/groups:"),
        st.Page(VIEWS / "report_card.py", title="Model report card", icon=":material/grading:"),
        st.Page(VIEWS / "sql_answers.py", title="SQL answers", icon=":material/database:"),
    ],
    "Pipeline": [st.Page(VIEWS / "data_health.py", title="Data health", icon=":material/monitor_heart:")],
})
with st.sidebar:
    st.caption(f"Data: {source}. " + ("Preview data, see Home." if source_note() else "Results from OpenLigaDB."))
navigation.run()
