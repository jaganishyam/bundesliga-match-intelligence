"""How good is the model on seasons it never saw?"""
import plotly.graph_objects as go
import streamlit as st

from db import query
from ui import BLUE, GREEN, GREY, LEAGUE_NAMES, MUTED, ORANGE, page_title, season_name, show, style

page_title("Model report card", "Fitted on 2010/11 to 2018/19, tested on every season after that. Nothing on this page was used for tuning.")

metrics = query("SELECT * FROM model_metric")
NAMES = {"elo": "Elo", "poisson": "Poisson goals", "baseline": "Historical averages"}
COLOURS = {"elo": BLUE, "poisson": GREEN, "baseline": GREY}
a, _ = st.columns([1, 3])
league = a.selectbox("League", ["all", "bl1", "bl2"], format_func=lambda lg: LEAGUE_NAMES.get(lg, "Both leagues"), key="rc_league")
total = metrics[(metrics["league_shortcut"] == league) & (metrics["season_start_year"] == 0)].set_index("model_name")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Elo", f"{total.loc['elo', 'brier_score']:.3f}")
c2.metric("Poisson goals", f"{total.loc['poisson', 'brier_score']:.3f}")
c3.metric("Historical averages", f"{total.loc['baseline', 'brier_score']:.3f}")
c4.metric("Better than the averages", f"{100 * (1 - total.loc['elo', 'brier_score'] / total.loc['baseline', 'brier_score']):.1f} %")
st.caption(f"Brier score over {int(total.loc['elo', 'n_matches']):,} matches. 0 is perfect, 0.667 is guessing one third for each result. Lower is better.")

left, right = st.columns(2, gap="large")
with left:
    st.subheader("Brier score per season")
    rows = metrics[(metrics["league_shortcut"] == league) & (metrics["season_start_year"] > 0)].sort_values("season_start_year")
    fig = go.Figure()
    dash = {"elo": "solid", "poisson": "dot", "baseline": "solid"}
    for model, name in NAMES.items():
        part = rows[rows["model_name"] == model]
        fig.add_trace(go.Scatter(x=[season_name(s) for s in part["season_start_year"]], y=part["brier_score"], name=name, mode="lines+markers",
                                 line=dict(color=COLOURS[model], width=2, dash=dash[model]), marker=dict(size=8), hovertemplate=f"{name}: %{{y:.3f}}<extra></extra>"))
    style(fig, height=420, hovermode="x unified")
    show(fig, key="brier")
    st.caption("The axis does not start at zero. Elo and Poisson lie almost on top of each other, they use the same ratings.")
with right:
    st.subheader("Calibration")
    labels = {"all": "All results", "home": "Home win", "draw": "Draw", "away": "Away win"}
    outcome = st.segmented_control("Result", list(labels), default="all", format_func=labels.get, key="rc_outcome", label_visibility="collapsed") or "all"
    cal = query("SELECT * FROM model_calibration WHERE model_name = 'elo' AND outcome = :o ORDER BY bucket", o=outcome)
    fig = go.Figure(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=MUTED, width=1, dash="dot"), name="Perfect", hoverinfo="skip"))
    fig.add_trace(go.Scatter(
        x=cal["mean_predicted"], y=cal["observed_share"], mode="lines+markers", name="Elo model", line=dict(color=BLUE, width=2),
        marker=dict(size=[max(9, min(26, n ** 0.42)) for n in cal["n_predictions"]], line=dict(color="#0D1B2E", width=2), opacity=1), customdata=cal["n_predictions"],
        hovertemplate="Predicted %{x:.0%}, happened %{y:.0%}<br>%{customdata:,} predictions<extra></extra>"))
    style(fig, height=375)
    fig.update_xaxes(title_text="Predicted", tickformat=".0%", range=[0, 1])
    fig.update_yaxes(title_text="Really happened", tickformat=".0%", range=[0, 1])
    show(fig, key="calibration")
    st.caption("Both leagues. Points on the dotted line are perfect. Big points stand for many predictions, small ones at the end for very few.")

st.subheader("How early can the season be called?")
sim = query("SELECT * FROM mart_sim_accuracy ORDER BY as_of_matchday")
fig = go.Figure()
for question, name, colour in (("title", "Title", BLUE), ("top4", "Top 4", ORANGE), ("relegation", "Bottom 3", GREEN)):
    part = sim[sim["question"] == question]
    fig.add_trace(go.Scatter(x=part["as_of_matchday"], y=1 - part["brier_score"] / part["naive_brier"], name=name, mode="lines",
                             line=dict(color=colour, width=2.5), hovertemplate=f"{name}: %{{y:.0%}}<extra></extra>"))
style(fig, height=360, hovermode="x unified")
fig.update_xaxes(title_text="After matchday", range=[0, 34], dtick=2)
fig.update_yaxes(tickformat=".0%", range=[-0.05, 1.05])
show(fig, key="sim_accuracy")
st.caption("Improvement of the simulation over giving every team the same chance. 100 % means decided.")

st.subheader("What the numbers say")
left, right = st.columns(2, gap="large")
left.markdown("**Works**\n\n- Probabilities are honest: 60 to 70 % really means about two out of three.\n- Top 4 chances are useful from the first weeks on.\n- The Bundesliga, where a few clubs are clearly stronger.")
right.markdown("**Does not work**\n\n- Draws: about every fourth match, but never the favourite outcome.\n- The 2. Bundesliga: teams are close and change every year.\n- Relegation before the season starts, barely better than guessing.\n- Promoted teams start as average teams and are rated too high at first.")
