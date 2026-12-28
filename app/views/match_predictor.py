"""Win, draw and loss probabilities and likely scorelines for two teams."""
from html import escape

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from db import params, query
from src.model.probabilities import goal_means, matrix_to_outcome, score_matrix
from ui import BLUE, CHALK, GOLD, GREY, ORANGE, SCALE, html, league_filter, page_title, pct, season_filter, show, style

page_title("Match predictor", "Two teams, one match. The probabilities come from their Elo ratings at the end of the chosen season.")

a, b, c, d = st.columns([1, 1, 1.4, 1.4])
league = league_filter(a, "mp")
season = season_filter(b, "mp", league)
ratings = query("""SELECT team_name, team_id, rating_after FROM mart_team_match
                   WHERE league_shortcut = :lg AND season_start_year = :s ORDER BY kickoff_utc""", lg=league, s=season).groupby("team_name").last()
names = ratings.sort_values("rating_after", ascending=False).index.tolist()
home = c.selectbox("Home team", names, index=1, key=f"mp_home_{league}_{season}")
away = d.selectbox("Away team", names, index=0, key=f"mp_away_{league}_{season}")
if home == away:
    st.info("Pick two different teams.")
    st.stop()

p = params()
gap = (ratings.loc[home, "rating_after"] + p["elo_home_bonus"] - ratings.loc[away, "rating_after"]) / 400
mean_home, mean_away = (float(x) for x in goal_means(gap, p[f"goal_base_{league}"], p["goal_slope"]))
matrix = score_matrix(mean_home, mean_away)
win, draw, loss = matrix_to_outcome(matrix)

html(f'<div class="split"><div style="flex:{win:.4f};background:{BLUE}">{pct(win)}</div><div style="flex:{draw:.4f};background:{GREY}">{pct(draw)}</div>'
     f'<div style="flex:{loss:.4f};background:{ORANGE}">{pct(loss)}</div></div>'
     f'<div class="split-names"><span style="flex:{win:.4f}">{escape(home)} wins</span><span style="flex:{draw:.4f}">Draw</span>'
     f'<span style="flex:{loss:.4f}">{escape(away)} wins</span></div>')

left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("Chance of every score")
    size = 6
    shown = matrix[:size, :size]
    best = np.unravel_index(shown.argmax(), shown.shape)
    fig = go.Figure(go.Heatmap(
        z=shown, x=list(range(size)), y=list(range(size)), colorscale=SCALE, showscale=False, xgap=2, ygap=2,
        hovertemplate=f"{home} %{{y}}:%{{x}} {away}<br>%{{z:.1%}}<extra></extra>"))
    for h in range(size):
        for g in range(size):
            dark = shown[h, g] > 0.8 * shown.max()
            fig.add_annotation(x=g, y=h, text=f"{100 * shown[h, g]:.1f}", showarrow=False, font=dict(color="#0D1B2E" if dark else CHALK, size=14))
    fig.add_shape(type="rect", x0=best[1] - .5, x1=best[1] + .5, y0=best[0] - .5, y1=best[0] + .5, line=dict(color=GOLD, width=3))
    style(fig, height=430, legend=False)
    fig.update_xaxes(title_text=f"Goals {away}", dtick=1, side="top")
    fig.update_yaxes(title_text=f"Goals {home}", dtick=1, autorange="reversed", showgrid=False)
    show(fig, key="scores")
    st.caption("Percent. The gold frame marks the most likely score.")
with right:
    st.subheader("Behind the numbers")
    x, y = st.columns(2)
    x.metric("Elo home", f"{ratings.loc[home, 'rating_after']:.0f}")
    y.metric("Elo away", f"{ratings.loc[away, 'rating_after']:.0f}")
    x.metric("Expected goals home", f"{mean_home:.2f}")
    y.metric("Expected goals away", f"{mean_away:.2f}")
    st.markdown(f"Playing at home is worth **{p['elo_home_bonus']:.0f} Elo points** in this model. It knows nothing about injuries, line-ups or transfers.")
    top = np.dstack(np.unravel_index(np.argsort(-matrix.ravel())[:5], matrix.shape))[0]
    st.markdown("**Most likely scores:** " + ", ".join(f"{h}:{g} ({pct(matrix[h, g], 1)})" for h, g in top))

st.subheader("Past meetings")
past = query("""SELECT kickoff_utc, league_shortcut, matchday, is_home, goals_for, goals_against FROM mart_team_match
                WHERE team_id = :h AND opponent_id = :a ORDER BY kickoff_utc DESC""", h=int(ratings.loc[home, "team_id"]), a=int(ratings.loc[away, "team_id"]))
if past.empty:
    st.write("These two have not met in the seasons covered here.")
else:
    wins, draws = int((past["goals_for"] > past["goals_against"]).sum()), int((past["goals_for"] == past["goals_against"]).sum())
    st.write(f"{len(past)} matches: {wins} wins for {home}, {draws} draws, {len(past) - wins - draws} wins for {away}.")
    past["Date"] = past["kickoff_utc"].dt.strftime("%d.%m.%Y")
    past["Match"] = [f"{home} – {away}" if h else f"{away} – {home}" for h in past["is_home"]]
    past["Score"] = [f"{int(f)}:{int(g)}" if h else f"{int(g)}:{int(f)}" for h, f, g in past[["is_home", "goals_for", "goals_against"]].itertuples(index=False)]
    st.dataframe(past[["Date", "Match", "Score", "matchday"]].rename(columns={"matchday": "Matchday"}), hide_index=True, width="stretch")
