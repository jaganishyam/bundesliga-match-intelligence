"""Simulated chances after every matchday."""
import plotly.graph_objects as go
import streamlit as st

from db import query
from ui import GREY, SERIES, league_filter, page_title, season_filter, show, style

page_title("Title race", "After every matchday the rest of the season is played 10,000 times. The lines show how often each team ended up there.")

a, b, c = st.columns([1, 1, 2], gap="large")
league = league_filter(a, "race")
season = season_filter(b, "race", league, table="sim_results")
QUESTIONS = {"Title": "p_title", "Top 4": "p_top4", "Bottom 3": "p_relegation"}
question = c.segmented_control("Chance of", list(QUESTIONS), default="Title", key="race_question") or "Title"
column = QUESTIONS[question]

sims = query("""SELECT s.*, t.team_name FROM sim_results s JOIN dim_team t ON t.team_id = s.team_id
                WHERE s.league_shortcut = :lg AND s.season_start_year = :s ORDER BY s.as_of_matchday""", lg=league, s=season)
# The most interesting teams: a real chance for a long time, but not decided from day one.
spread = sims.groupby("team_name")[column].apply(lambda p: (p * (1 - p)).sum() + 0.3 * p.mean()).sort_values(ascending=False)
teams = sims["team_name"].drop_duplicates().sort_values().tolist()
chosen = st.multiselect("Highlighted teams (up to 5)", teams, default=spread.index[:4].tolist(), max_selections=5, key=f"race_teams_{league}_{season}_{column}")

fig = go.Figure()
for team, rows in sims.groupby("team_name"):
    if team not in chosen:
        fig.add_trace(go.Scatter(x=rows["as_of_matchday"], y=rows[column], mode="lines", line=dict(color=GREY, width=1), opacity=0.35, showlegend=False, hoverinfo="skip"))
for colour, team in zip(SERIES, chosen):
    rows = sims[sims["team_name"] == team]
    fig.add_trace(go.Scatter(x=rows["as_of_matchday"], y=rows[column], mode="lines", name=team, line=dict(color=colour, width=2.5),
                             hovertemplate=f"{team}: %{{y:.1%}}<extra></extra>"))
style(fig, height=480, hovermode="x unified")
fig.update_xaxes(title_text="After matchday (0 = before the season)", range=[0, 34], dtick=2)
fig.update_yaxes(tickformat=".0%", range=[-0.02, 1.02])
show(fig, key="race_lines")

st.subheader("The odds on one evening")
last = int(sims["as_of_matchday"].max())
day = st.slider("After matchday", 0, last, min(24, last), key=f"race_day_{league}_{season}")
table = sims[sims["as_of_matchday"] == day].sort_values("expected_points", ascending=False)
final = query("SELECT team_id, position, points FROM mart_league_table WHERE league_shortcut = :lg AND season_start_year = :s AND matchday = 34", lg=league, s=season)
table = table.merge(final, on="team_id")
percent = lambda name: st.column_config.ProgressColumn(name, format="percent", min_value=0, max_value=1, color=SERIES[0])  # noqa: E731
st.dataframe(
    table[["team_name", "expected_points", "p_title", "p_top4", "p_relegation", "points", "position"]], hide_index=True, width="stretch", height=670,
    column_config={
        "team_name": "Club", "expected_points": st.column_config.NumberColumn("Expected points", format="%.1f"),
        "p_title": percent("Title"), "p_top4": percent("Top 4"), "p_relegation": percent("Bottom 3"),
        "points": "Real points", "position": "Real place"})
if league == "bl2":
    st.caption("In the 2. Bundesliga places 1 and 2 go up directly and place 3 plays for promotion. In both leagues place 16 is a playoff, so bottom 3 does not always mean relegation.")
else:
    st.caption("Place 16 plays a playoff against the third of the 2. Bundesliga, so bottom 3 does not always mean relegation.")
