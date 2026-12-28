"""Pipeline log, quality rules and everything that does not add up."""
import plotly.graph_objects as go
import streamlit as st

from db import answer, query, source_note
from ui import LEAGUE_NAMES, PANEL, html, page_title, season_name, show, style

page_title("Data health", "OpenLigaDB is filled in by volunteers, so gaps are normal. This page shows them instead of hiding them.")
if note := source_note():
    html(f'<div class="note">{note}</div>')

rules = query("SELECT rule_name, table_name, severity, passed, failed_rows, checked_at FROM dq_results WHERE run_id = (SELECT MAX(run_id) FROM dq_results) ORDER BY check_id")
status = query("SELECT * FROM season_status")
log = query("SELECT * FROM etl_run_log ORDER BY run_id DESC")
bad = rules[~rules["passed"].astype(bool)]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Complete seasons", f"{int(status['is_complete'].sum())} of {len(status)}")
c2.metric("Rules passed", f"{len(rules) - len(bad)} of {len(rules)}")
c3.metric("Failed ERROR rules", int((bad["severity"] == "ERROR").sum()))
c4.metric("Last run", f"{log['started_at'].max():%d %b %Y}")

tab_rules, tab_goals, tab_points, tab_log = st.tabs(["Quality rules", "Missing goals", "Points check", "Run log"])
with tab_rules:
    st.caption("A failed ERROR rule stops the run before the tables of this app are rebuilt. A WARN rule points to a gap in the source data.")
    shown = rules.assign(result=["✓ pass" if ok else "✗ fail" for ok in rules["passed"].astype(bool)])[["result", "severity", "rule_name", "table_name", "failed_rows"]]
    st.dataframe(shown, hide_index=True, width="stretch", height=38 + 35 * len(shown), column_config={
        "result": "Result", "severity": "Severity", "rule_name": st.column_config.TextColumn("Rule", width="large"), "table_name": "Table", "failed_rows": "Failed rows"})
    if not status["is_complete"].astype(bool).all():
        st.markdown("**Seasons that are not complete**")
        st.dataframe(status[~status["is_complete"].astype(bool)], hide_index=True)

with tab_goals:
    st.caption("Share of matches where the number of goal entries differs from the final score. High values mean nobody entered the scorers.")
    goals = answer("12")[3]
    grid = goals.pivot(index="league_shortcut", columns="season_start_year", values="mismatch_pct")
    fig = go.Figure(go.Heatmap(
        z=grid.values, x=[season_name(s) for s in grid.columns], y=[LEAGUE_NAMES[lg] for lg in grid.index], xgap=2, ygap=2, zmin=0, zmax=100,
        colorscale=[[0, PANEL], [1, "#d95926"]], showscale=False, texttemplate="%{z:.0f}", hovertemplate="%{y} %{x}: %{z:.1f} %<extra></extra>"))
    style(fig, height=230, legend=False)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    show(fig, key="gaps")
    st.caption("Percent. Empty cells: the season is not loaded.")
    st.dataframe(goals.rename(columns=lambda c: c.replace("_", " ")), hide_index=True, width="stretch")

with tab_points:
    checked = query("SELECT COUNT(*) AS n, SUM(CASE WHEN points_diff <> 0 THEN 1 ELSE 0 END) AS off FROM table_validation").iloc[0]
    if checked.n:
        st.markdown(f"**{int(checked.n)} team-seasons** compared with the API table, **{int(checked.off or 0)}** differ.")
    else:
        st.markdown("The official tables are not loaded yet.")
    exceptions = query("""SELECT e.league_shortcut, e.season_start_year, t.team_name, e.points, e.reason, e.is_documented
                          FROM validation_exception e JOIN dim_team t ON t.team_id = e.team_id ORDER BY e.season_start_year""")
    if len(exceptions):
        exceptions["season_start_year"] = exceptions["season_start_year"].map(season_name)
        exceptions["is_documented"] = exceptions["is_documented"].astype(bool)
        st.dataframe(exceptions, hide_index=True, width="stretch", column_config={
            "league_shortcut": "League", "season_start_year": "Season", "team_name": "Club", "points": "Points",
            "reason": st.column_config.TextColumn("Reason", width="large"), "is_documented": "Explained"})
    st.caption("The API table is calculated from results and ignores points deductions, so those are listed here from a separate file.")
    rejects = query("SELECT * FROM etl_reject")
    if len(rejects):
        st.markdown("**Rows that were not loaded, or repaired on the way**")
        st.dataframe(rejects, hide_index=True, width="stretch")

with tab_log:
    log["seconds"] = (log["finished_at"] - log["started_at"]).dt.total_seconds().round(1)
    st.dataframe(log[["run_id", "pipeline_step", "started_at", "seconds", "status", "rows_extracted", "rows_loaded", "error_message"]],
                 hide_index=True, width="stretch", height=560, column_config={
                     "run_id": "Run", "pipeline_step": "Step", "started_at": st.column_config.DatetimeColumn("Started (UTC)", format="DD.MM.YYYY HH:mm:ss", timezone="UTC"),
                     "seconds": "Seconds", "status": "Status", "rows_extracted": "Read", "rows_loaded": "Loaded", "error_message": "Error"})
