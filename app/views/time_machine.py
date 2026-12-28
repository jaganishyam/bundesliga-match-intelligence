"""League table as of any matchday, the season as an animation, and expected points."""
import plotly.graph_objects as go
import streamlit as st

from db import query
from ui import BLUE, CHALK, GOLD, GREY, LINE, MUTED, ORANGE, PANEL, league_filter, league_table, page_title, season_filter, season_name, show, style

page_title("Time machine table", "Pick a matchday and see the table as it stood then, rebuilt from the match results.")

a, b, c = st.columns([1, 1, 2], gap="large")
league = league_filter(a, "tm")
season = season_filter(b, "tm", league)
table = query("SELECT * FROM mart_league_table WHERE league_shortcut = :lg AND season_start_year = :s ORDER BY matchday, position", lg=league, s=season)
played = query("SELECT MAX(matchday) AS d FROM mart_team_match WHERE league_shortcut = :lg AND season_start_year = :s", lg=league, s=season)["d"].iloc[0]
matchday = c.slider("Matchday", 1, 34, int(played), key=f"tm_day_{league}_{season}")

tab_table, tab_race, tab_luck = st.tabs(["Table", "Play the season", "Lucky and unlucky"])

with tab_table:
    now = table[table["matchday"] == matchday].copy()
    before = table[table["matchday"] == matchday - 1].set_index("team_id")["position"]
    now["previous"] = now["team_id"].map(before)
    matches = query("""SELECT team_id, points FROM mart_team_match
                       WHERE league_shortcut = :lg AND season_start_year = :s AND matchday <= :d ORDER BY matchday""", lg=league, s=season, d=matchday)
    league_table(now, matches.groupby("team_id")["points"].apply(lambda p: p.tail(5).tolist()).to_dict())
    deductions = query("""SELECT t.team_name, e.points, e.reason FROM validation_exception e JOIN dim_team t ON t.team_id = e.team_id
                          WHERE e.exception_type = 'points_deduction' AND e.league_shortcut = :lg AND e.season_start_year = :s""", lg=league, s=season)
    for row in deductions.itertuples():
        st.caption(f"{row.team_name}: {-row.points} points were deducted that season. This table counts match results only.")

with tab_race:
    st.caption("Press play to watch the points add up. Gold is the leader, orange the bottom three.")
    teams = table[["team_id", "team_name"]].drop_duplicates().sort_values("team_id")
    order = teams["team_id"].tolist()

    def frame(day):
        rows = table[table["matchday"] == day].set_index("team_id").loc[order]
        colours = [GOLD if p == 1 else BLUE if p <= 4 else ORANGE if p >= 16 else GREY for p in rows["position"]]
        return go.Bar(
            x=rows["points"], y=rows["position"], orientation="h", marker=dict(color=colours, cornerradius=4), width=0.78,
            text=[f"{name}  {int(points)}" for name, points in zip(rows["team_name"], rows["points"])], textposition="outside", cliponaxis=False,
            textfont=dict(color=CHALK, size=14), hovertemplate="%{text} points<extra></extra>")

    days = list(range(1, int(played) + 1))
    fig = go.Figure(frame(1), frames=[go.Frame(data=[frame(d)], name=str(d)) for d in days])
    style(fig, height=640, legend=False)
    fig.update_yaxes(range=[18.6, 0.4], tickmode="linear", dtick=1, showgrid=False)
    fig.update_xaxes(range=[0, table["points"].max() * 1.32], title_text="Points", showgrid=False)
    step = dict(frame=dict(duration=550, redraw=False), transition=dict(duration=450, easing="cubic-in-out"), fromcurrent=True)
    fig.update_layout(
        margin=dict(b=90),
        updatemenus=[dict(type="buttons", direction="left", x=0, y=-0.13, xanchor="left", yanchor="top", showactive=False,
                          bgcolor=PANEL, bordercolor=LINE, font=dict(color=CHALK),
                          buttons=[dict(label="Play", method="animate", args=[None, step]),
                                   dict(label="Pause", method="animate", args=[[None], dict(mode="immediate", frame=dict(duration=0), transition=dict(duration=0))])])],
        sliders=[dict(active=0, x=0.16, len=0.84, y=-0.1, currentvalue=dict(prefix="Matchday ", font=dict(color=CHALK, size=16)), tickcolor=MUTED,
                      font=dict(color=MUTED), bgcolor=LINE, activebgcolor=GOLD, bordercolor=LINE,
                      steps=[dict(label=str(d), method="animate", args=[[str(d)], dict(mode="immediate", frame=dict(duration=250, redraw=False), transition=dict(duration=200))]) for d in days])],
    )
    show(fig, key="race")

with tab_luck:
    st.caption(f"Points in {season_name(season)} against the points the Elo model expected before each match. A big plus is luck, or a team that was better than its rating.")
    luck = query("SELECT * FROM mart_expected_points WHERE league_shortcut = :lg AND season_start_year = :s ORDER BY difference", lg=league, s=season)
    fig = go.Figure(go.Bar(
        x=luck["difference"], y=luck["team_name"], orientation="h",
        marker=dict(color=[BLUE if d >= 0 else ORANGE for d in luck["difference"]], cornerradius=4),
        text=[f"{d:+.1f}" for d in luck["difference"]], textposition="outside", cliponaxis=False, textfont=dict(color=CHALK),
        customdata=luck[["points", "expected_points"]], hovertemplate="%{y}<br>%{customdata[0]:.0f} points, expected %{customdata[1]:.1f}<extra></extra>"))
    style(fig, height=600, legend=False)
    fig.update_xaxes(title_text="Points above or below expectation", showgrid=True, gridcolor="#1f334e", zeroline=True, zerolinecolor=MUTED)
    fig.update_yaxes(showgrid=False)
    show(fig, key="luck")
