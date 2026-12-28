"""How much is playing at home worth, and what happened without fans?"""
import numpy as np
import plotly.graph_objects as go
import streamlit as st

from db import answer, query
from ui import BLUE, CHALK, GREY, MUTED, NIGHT, ORANGE, bars, league_filter, page_title, season_name, show, style

page_title("Home advantage lab", "In 2020/21 almost every match was played without fans. That is the closest football gets to an experiment on what fans are worth.")

a, _ = st.columns([1, 3])
league = league_filter(a, "ha")
data = query("SELECT * FROM mart_home_advantage WHERE league_shortcut = :lg", lg=league)
counts = ["matches", "home_wins", "draws", "away_wins", "home_goals", "away_goals"]
by_season = data.groupby("season_start_year")[counts].sum()
by_crowd = data.groupby("crowd")[counts].sum()
rate = 100 * by_season["home_wins"] / by_season["matches"]

if "Closed doors" in by_crowd.index:
    fans, empty = by_crowd.loc["With fans"], by_crowd.loc["Closed doors"]
    share = lambda row: row["home_wins"] / row["matches"]  # noqa: E731
    change = 100 * (share(empty) - share(fans))
    chance = 196 * np.sqrt(sum(share(r) * (1 - share(r)) / r["matches"] for r in (fans, empty)))
    c1, c2, c3 = st.columns(3)
    c1.metric("Home wins with fans", f"{100 * share(fans):.1f} %", help=f"{int(fans['matches']):,} matches")
    c2.metric("Home wins behind closed doors", f"{100 * share(empty):.1f} %", f"{change:+.1f} points", delta_color="off", help=f"{int(empty['matches']):,} matches")
    c3.metric("Range of pure chance", f"± {chance:.1f} points", help="95 % range for a difference between two groups of this size")
    if chance < abs(change) < 1.25 * chance:
        st.markdown(f"The difference of {abs(change):.1f} points is **only just bigger than chance explains**. It is a hint that fans matter, not a proof.")
    elif abs(change) > chance:
        st.markdown(f"The difference of {abs(change):.1f} points is **bigger than chance alone explains**.")
    else:
        st.markdown(f"The difference of {abs(change):.1f} points is **within the range of pure chance**. This data does not prove that the missing fans changed home wins in this league.")

st.subheader("Home win rate per season")
fig = go.Figure(bars([season_name(s) for s in rate.index], rate, highlight=[s == 2020 for s in rate.index],
                     text=[f"{r:.1f}" for r in rate], textposition="inside", insidetextanchor="middle", textangle=0,
                     insidetextfont=dict(color=[NIGHT if s == 2020 else CHALK for s in rate.index]), hovertemplate="%{x}: %{y:.1f} % home wins<extra></extra>"))
style(fig, height=380, legend=False)
fig.add_hline(y=rate.mean(), line=dict(color=MUTED, width=1, dash="dot"))
fig.update_yaxes(ticksuffix=" %", range=[0, rate.max() * 1.15])
show(fig, key="rate")
st.caption(f"Dotted line: average of all seasons, {rate.mean():.1f} %. Gold: 2020/21, played almost completely without fans. The last nine matchdays of 2019/20 were empty too.")

left, right = st.columns(2, gap="large")
with left:
    st.subheader("How matches end")
    fig = go.Figure()
    for column, label, colour in (("home_wins", "Home win", BLUE), ("draws", "Draw", GREY), ("away_wins", "Away win", ORANGE)):
        fig.add_trace(go.Bar(x=[season_name(s) for s in by_season.index], y=100 * by_season[column] / by_season["matches"], name=label,
                             marker=dict(color=colour, line=dict(color="#0D1B2E", width=2)), hovertemplate=f"%{{x}} {label.lower()}: %{{y:.1f}} %<extra></extra>"))
    style(fig, height=380, barmode="stack", bargap=0.2)
    fig.update_yaxes(ticksuffix=" %", range=[0, 100])
    show(fig, key="outcomes")
with right:
    st.subheader("When goals are scored")
    minutes = query("SELECT minute_bucket, SUM(goals) AS goals FROM mart_goal_minutes WHERE league_shortcut = :lg GROUP BY minute_bucket ORDER BY minute_bucket", lg=league)
    if minutes.empty:
        st.write("No goal minutes loaded for this league.")
    else:
        fig = go.Figure(bars(minutes["minute_bucket"], minutes["goals"], text=[f"{100 * g / minutes['goals'].sum():.0f} %" for g in minutes["goals"]],
                             textposition="outside", textfont=dict(color=CHALK), hovertemplate="Minute %{x}: %{y:,} goals<extra></extra>"))
        style(fig, height=380, legend=False)
        fig.update_yaxes(range=[0, minutes["goals"].max() * 1.15])
        show(fig, key="minutes")
        st.caption("Added time counts for the bucket before it, which helps the last bucket of each half.")

st.subheader("Fans in the stadium")
stadiums, correlation = answer("9a")[3], answer("9b")[3]
if stadiums.empty:
    st.write("Attendance is not in the current data. It appears here after the pipeline has loaded the full OpenLigaDB matches.")
else:
    left, right = st.columns([3, 2], gap="large")
    left.dataframe(stadiums, hide_index=True, width="stretch", height=390, column_config={
        "stadium": "Stadium", "city": "City", "matches": "Matches", "avg_attendance": st.column_config.NumberColumn("Average", format="localized"),
        "highest": st.column_config.NumberColumn("Highest", format="localized")})
    row = correlation[correlation["league_shortcut"] == league]
    if len(row):
        right.metric("Attendance and home points", f"{row['correlation'].iloc[0]:.2f}", help="Correlation over all matches with spectators")
        right.metric("Same, within each club", f"{row['correlation_within_club'].iloc[0]:.2f}", help="Compares a club only with itself")
        right.markdown("1 would be a perfect link, 0 is none. The second number is the fair one: big clubs have big stadiums and good teams, which has little to do with the crowd on a given day.")
