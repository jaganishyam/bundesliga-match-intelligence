"""One club: Elo curve, home and away points, last results."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from db import query
from ui import BLUE, GREEN, LEAGUE_NAMES, MUTED, ORANGE, form_boxes, html, page_title, season_name, show, style

page_title("Team profile", "How strong was a club over the years, and where did it get its points?")

teams = query("SELECT team_id, team_name FROM mart_team_match GROUP BY team_id, team_name ORDER BY team_name")
names = teams["team_name"].tolist()
a, b = st.columns([1, 2], gap="large")
start = next((i for i, n in enumerate(names) if "Dortmund" in n), 0)
name = a.selectbox("Club", names, index=start, key="team")
team = int(teams.loc[teams["team_name"] == name, "team_id"].iloc[0])
matches = query("SELECT * FROM mart_team_match WHERE team_id = :t ORDER BY kickoff_utc", t=team)
seasons = sorted(matches["season_start_year"].unique())
if len(seasons) > 1:
    first, last = b.select_slider("Seasons", seasons, value=(seasons[0], seasons[-1]), format_func=season_name, key=f"team_seasons_{team}")
    matches = matches[matches["season_start_year"].between(first, last)]

best = matches.loc[matches["rating_after"].idxmax()]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Matches", f"{len(matches):,}")
c2.metric("Points per match", f"{matches['points'].mean():.2f}")
c3.metric("Highest Elo", f"{best.rating_after:.0f}", help=f"{best.kickoff_utc:%d %B %Y}, {LEAGUE_NAMES[best.league_shortcut]}")
c4.metric("Latest Elo", f"{matches['rating_after'].iloc[-1]:.0f}")

st.subheader("Elo rating")
fig, seen = go.Figure(), set()
for (league, season), rows in matches.groupby(["league_shortcut", "season_start_year"]):
    fig.add_trace(go.Scatter(
        x=rows["kickoff_utc"], y=rows["rating_after"], mode="lines", name=LEAGUE_NAMES[league], legendgroup=league, showlegend=league not in seen,
        line=dict(color=BLUE if league == "bl1" else ORANGE, width=2), customdata=rows[["opponent_name", "goals_for", "goals_against"]],
        hovertemplate="%{x|%d %b %Y}<br>Elo %{y:.0f} after %{customdata[1]}:%{customdata[2]} against %{customdata[0]}<extra></extra>"))
    seen.add(league)
style(fig, height=400)
fig.add_hline(y=1500, line=dict(color=MUTED, width=1, dash="dot"), annotation_text="league average", annotation_font_color=MUTED, annotation_position="bottom left")
show(fig, key="elo")
st.caption("Each league has its own scale with 1500 as the average, so a rating in the 2. Bundesliga cannot be compared with one in the Bundesliga. Gaps are summer breaks or years in another league.")

left, right = st.columns([1, 1], gap="large")
with left:
    st.subheader("Points per match, home and away")
    split = matches.assign(where=matches["is_home"].map(lambda h: "Home" if h else "Away")).groupby(["season_start_year", "where"])["points"].mean().unstack()
    fig = go.Figure()
    for where, colour in (("Home", BLUE), ("Away", GREEN)):
        fig.add_trace(go.Bar(x=[season_name(s) for s in split.index], y=split[where], name=where, marker=dict(color=colour, cornerradius=4),
                             hovertemplate=f"%{{x}} {where.lower()}: %{{y:.2f}}<extra></extra>"))
    style(fig, height=380, barmode="group", bargap=0.3, bargroupgap=0.08)
    show(fig, key="home_away")
with right:
    st.subheader("Last 10 results")
    last_ten = matches.tail(10).iloc[::-1]
    html(form_boxes(last_ten["points"].iloc[::-1]))
    st.dataframe(
        pd.DataFrame({
            "Date": last_ten["kickoff_utc"].dt.strftime("%d.%m.%Y"), "": last_ten["is_home"].map(lambda h: "Home" if h else "Away"),
            "Opponent": last_ten["opponent_name"],
            "Result": last_ten["goals_for"].astype(int).astype(str) + ":" + last_ten["goals_against"].astype(int).astype(str),
            "Elo": (last_ten["rating_after"] - last_ten["rating_before"]).map("{:+.0f}".format)}),
        hide_index=True, width="stretch", height=388)
