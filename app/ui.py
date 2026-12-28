"""Look and feel: colours, chart style, filters and small HTML pieces."""
from html import escape

import plotly.graph_objects as go
import streamlit as st

from db import query

NIGHT, PANEL, LINE = "#0D1B2E", "#13233A", "#2A3F5A"
CHALK, MUTED, GREY = "#F3F6F2", "#A9BACD", "#6F8299"
GOLD = "#FFD23F"  # interface accent and "look here", never a data series
# Checked for colour-blind readers on the panel colour. Order matters.
SERIES = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"]
BLUE, ORANGE, GREEN = SERIES[:3]
SCALE = [[0, PANEL], [0.35, "#1b4a86"], [0.7, "#3987e5"], [1, "#cfe4ff"]]

LEAGUE_NAMES = {"bl1": "Bundesliga", "bl2": "2. Bundesliga"}
RESULT_COLOURS = {"W": BLUE, "D": GREY, "L": ORANGE}

CSS = f"""
<style>
h1, h2, h3 {{ letter-spacing: 0; line-height: 1.1; }}
h1 {{ font-weight: 700 !important; font-size: 2.9rem !important; padding-bottom: .1rem !important; }}
h3 {{ font-weight: 600 !important; }}
.lead {{ color: {MUTED}; font-size: 1.08rem; max-width: 68ch; margin: 0 0 1rem; }}
[data-testid="stMetric"] {{ border-left: 3px solid {LINE}; padding: .1rem 0 .1rem .9rem; }}
[data-testid="stMetricValue"] {{ font-family: 'Barlow Condensed', sans-serif; font-weight: 600; font-size: 2.3rem; }}
[data-testid="stMetricLabel"] p {{ color: {MUTED}; font-size: .95rem; }}
.note {{ background: {PANEL}; border-left: 3px solid {GOLD}; padding: .7rem 1rem; margin: 0 0 1.2rem; max-width: 90ch; font-size: .97rem; }}

.league {{ width: 100%; border-collapse: collapse; font-size: 1rem; font-variant-numeric: tabular-nums; }}
.league th {{ color: {MUTED}; font-weight: 500; text-align: right; padding: .35rem .6rem; border-bottom: 1px solid {LINE}; }}
.league td {{ text-align: right; padding: .38rem .6rem; border-bottom: 1px solid #1c2f49; }}
.league .club {{ text-align: left; font-weight: 600; }}
.league .pts {{ font-family: 'Barlow Condensed', sans-serif; font-size: 1.25rem; font-weight: 700; }}
.league .pos {{ width: 3.2rem; border-left: 4px solid transparent; font-weight: 600; }}
.league tr.top .pos {{ border-left-color: {BLUE}; }}
.league tr.down .pos {{ border-left-color: {ORANGE}; }}
.league tr.first .pos {{ border-left-color: {GOLD}; }}
.league .move {{ color: {MUTED}; font-size: .85rem; width: 3rem; }}
.league-wrap {{ overflow-x: auto; }}
.key {{ color: {MUTED}; font-size: .9rem; margin-top: .6rem; }}
.key i {{ display: inline-block; width: .8rem; height: .8rem; margin: 0 .4rem 0 1rem; vertical-align: -1px; }}
.key i:first-child {{ margin-left: 0; }}

.form b {{ display: inline-block; width: 1.45rem; line-height: 1.45rem; text-align: center; border-radius: 2px;
  font-size: .85rem; color: #fff; margin-left: 3px; }}
.split {{ display: flex; gap: 2px; height: 3.4rem; margin: .4rem 0 .3rem; }}
.split div {{ display: flex; align-items: center; justify-content: center; min-width: 2.6rem; color: #fff;
  font-family: 'Barlow Condensed', sans-serif; font-size: 1.6rem; font-weight: 700; }}
.split-names {{ display: flex; gap: 2px; color: {MUTED}; margin-bottom: 1rem; }}
.split-names span {{ min-width: 2.6rem; text-align: center; line-height: 1.25; }}
[data-testid="stMultiSelect"] [data-tag], [data-testid="stMultiSelect"] [data-tag] * {{ color: {NIGHT} !important; }}
</style>
"""


def html(content):
    st.markdown(content, unsafe_allow_html=True)


def page_title(title, lead):
    st.title(title)
    html(f'<p class="lead">{escape(lead)}</p>')


def season_name(year):
    return f"{int(year)}/{(int(year) + 1) % 100:02d}"


def pct(value, digits=0):
    return f"{100 * value:.{digits}f} %"


# --- filters ---------------------------------------------------------------

def league_filter(column, key):
    leagues = query("SELECT league_shortcut FROM dim_league ORDER BY tier")["league_shortcut"].tolist()
    return column.selectbox("League", leagues, format_func=lambda lg: LEAGUE_NAMES.get(lg, lg), key=f"{key}_league")


def season_filter(column, key, league, table="mart_league_table"):
    seasons = query(f"SELECT DISTINCT season_start_year AS s FROM {table} WHERE league_shortcut = :lg ORDER BY s DESC", lg=league)["s"]
    return int(column.selectbox("Season", seasons.tolist(), format_func=season_name, key=f"{key}_season"))


# --- charts ----------------------------------------------------------------

def style(fig, height=420, legend=True, **layout):
    """The same quiet frame for every chart."""
    fig.update_layout(
        height=height, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Barlow, sans-serif", size=14, color=CHALK),
        margin=dict(l=10, r=10, t=40 if legend else 14, b=10), showlegend=legend,
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(color=MUTED)),
        hoverlabel=dict(bgcolor=PANEL, bordercolor=LINE, font=dict(family="Barlow, sans-serif", color=CHALK)),
        **layout,
    )
    fig.update_xaxes(gridcolor="rgba(0,0,0,0)", linecolor=LINE, tickfont=dict(color=MUTED), title=dict(font=dict(color=MUTED, size=14), standoff=10), automargin=True, zeroline=False)
    fig.update_yaxes(gridcolor="#1f334e", linecolor="rgba(0,0,0,0)", tickfont=dict(color=MUTED),
                     title=dict(font=dict(color=MUTED, size=14), standoff=10), automargin=True, zeroline=False)
    return fig


def show(fig, key=None):
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=key, theme=None)


def bars(x, y, highlight=None, colour=BLUE, **kwargs):
    """Bar trace. highlight: list of True/False, highlighted bars are gold."""
    colours = [GOLD if h else colour for h in highlight] if highlight is not None else colour
    return go.Bar(x=x, y=y, marker=dict(color=colours, cornerradius=4), **kwargs)


# --- HTML pieces -----------------------------------------------------------

def form_boxes(points):
    """Last results as W D L boxes, oldest on the left."""
    letters = ["W" if p == 3 else "D" if p == 1 else "L" for p in points]
    return '<span class="form">' + "".join(f'<b style="background:{RESULT_COLOURS[x]}">{x}</b>' for x in letters) + "</span>"


def league_table(df, form=None):
    """League table with zones, movement and form. df needs position, previous, team_name ..."""
    rows = []
    for r in df.itertuples():
        zone = "first" if r.position == 1 else "top" if r.position <= 4 else "down" if r.position >= 16 else ""
        move = r.previous - r.position if r.previous == r.previous else 0
        arrow = f"▲ {int(move)}" if move > 0 else f"▼ {int(-move)}" if move < 0 else ""
        rows.append(
            f'<tr class="{zone}"><td class="pos">{r.position}</td><td class="move">{arrow}</td><td class="club">{escape(r.team_name)}</td>'
            f"<td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td>{int(r.goals_for)}:{int(r.goals_against)}</td>"
            f'<td>{int(r.goal_diff):+d}</td><td class="pts">{int(r.points)}</td><td>{form_boxes(form.get(r.team_id, [])) if form else ""}</td></tr>')
    html('<div class="league-wrap"><table class="league"><thead><tr><th class="pos"></th><th></th><th class="club">Club</th><th>Played</th><th>Won</th>'
         "<th>Drawn</th><th>Lost</th><th>Goals</th><th>Diff</th><th>Points</th><th>Last 5</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>")
    html(f'<div class="key"><i style="background:{GOLD}"></i>First<i style="background:{BLUE}"></i>Top 4'
         f'<i style="background:{ORANGE}"></i>Bottom 3</div>')
