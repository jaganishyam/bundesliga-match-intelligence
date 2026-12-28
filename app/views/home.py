"""Start page: match replay and the headline numbers."""
from html import escape

import streamlit as st

from db import query, source_note
from pitch import replay
from ui import LEAGUE_NAMES, html, page_title, pct, season_name

page_title("Bundesliga Match Intelligence",
           "Sixteen seasons of the 1. and 2. Bundesliga, an Elo rating for every club, and 10,000 simulated endings for every matchday.")

if note := source_note():
    html(f'<div class="note">{escape(note)}</div>')

comebacks = query("SELECT * FROM mart_comeback ORDER BY goals_behind DESC, kickoff_utc DESC, goal_no")
if len(comebacks):
    games = comebacks.drop_duplicates("match_id").set_index("match_id")

    def label(match_id):
        g = games.loc[match_id]
        return (f"{g.home_short} – {g.away_short}, {LEAGUE_NAMES[g.league_shortcut]} {season_name(g.season_start_year)}, "
                f"matchday {g.matchday} ({g.goals_behind} goals behind)")

    left, right = st.columns([1, 1], vertical_alignment="bottom")
    left.subheader("Replay a comeback")
    chosen = right.selectbox("Match", games.index.tolist(), format_func=label)
    html(replay(comebacks[comebacks["match_id"] == chosen]))
    st.caption("Goals, minutes and scorers are real. The ball reaches the goal in the minute it was scored, the passes in between are made up.")

totals = query("""SELECT COUNT(*) AS matches, SUM(CASE WHEN home_scored > 0 THEN 1 ELSE 0 END) AS home_wins, SUM(goals) AS goals
                  FROM (SELECT goals_for + goals_against AS goals, goals_for - goals_against AS home_scored
                        FROM mart_team_match WHERE is_home) x""").iloc[0]
metric = query("SELECT model_name, brier_score FROM model_metric WHERE league_shortcut = 'all' AND season_start_year = 0").set_index("model_name")["brier_score"]
clubs = query("SELECT COUNT(DISTINCT team_id) AS n FROM mart_team_match")["n"].iloc[0]

a, b, c, d = st.columns(4)
a.metric("Matches", f"{int(totals.matches):,}")
b.metric("Clubs", int(clubs))
c.metric("Goals per match", f"{totals.goals / totals.matches:.2f}")
d.metric("Home wins", pct(totals.home_wins / totals.matches, 1))

st.subheader("About this project")
left, right = st.columns(2, gap="large")
left.markdown(
    "Every season has 306 matches per league and one table that decides titles and relegation. This project collects the matches from the free "
    "OpenLigaDB API, rebuilds each table from the raw results and checks it against the official one.\n\n"
    "On top of that sits an Elo rating. It is fitted on 2010/11 to 2018/19 only and then tested on the seasons after that.")
right.markdown(
    f"On those unseen seasons the model scores **{metric['elo']:.3f}** on the Brier scale (lower is better). Always quoting the historical "
    f"averages scores {metric['baseline']:.3f}.\n\n"
    "Where it fails is on the report card too: draws, promoted teams and the 2. Bundesliga.")
