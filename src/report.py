"""Writes docs/report.md with the numbers that are in the database right now."""
from datetime import datetime, timezone
from math import sqrt

import pandas as pd
from sqlalchemy import text

from src.analysis import run_query
from src.config import DOCS_DIR, N_SIMS, ROOT

LEAGUE_NAMES = {"bl1": "Bundesliga", "bl2": "2. Bundesliga"}


def season_name(year):
    return f"{int(year)}/{(int(year) + 1) % 100:02d}"


def markdown_table(df, limit=None):
    """Small markdown table without extra packages."""
    df = df.head(limit) if limit else df
    if df.empty:
        return "_no rows_"
    df = df.copy()
    for column in df.select_dtypes("float"):
        if (df[column].dropna() % 1 == 0).all():  # integers that became float because of a NULL
            df[column] = df[column].astype("Int64")
    if "season_start_year" in df:
        df["season_start_year"] = df["season_start_year"].map(lambda y: season_name(y) if str(y).isdigit() else y)
        df = df.rename(columns={"season_start_year": "season"})
    df = df.rename(columns={"league_shortcut": "league"})
    head = "| " + " | ".join(c.replace("_", " ") for c in df.columns) + " |"
    line = "|" + "---|" * len(df.columns)
    rows = ["| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([head, line, *rows])


def _home_advantage(read):
    df = read("""SELECT league_shortcut, crowd, SUM(matches)::INT AS matches, SUM(home_wins)::INT AS home_wins,
                        SUM(home_goals - away_goals)::INT AS goal_diff
                 FROM mart_home_advantage GROUP BY 1, 2 ORDER BY 1, 2 DESC""")
    df["home_win_pct"] = (100 * df["home_wins"] / df["matches"]).round(1)
    df["margin"] = [f"± {196 * sqrt(p * (1 - p) / n):.1f}" for p, n in zip(df["home_win_pct"] / 100, df["matches"])]
    df["home_goal_diff_per_match"] = (df["goal_diff"] / df["matches"]).round(2)
    return df.drop(columns=["home_wins", "goal_diff"])


def _home_sentence(df):
    lines = []
    for league, group in df.groupby("league_shortcut"):
        rows = group.set_index("crowd")
        if {"With fans", "Closed doors"} <= set(rows.index):
            fans, empty = rows.loc["With fans"], rows.loc["Closed doors"]
            change = empty["home_win_pct"] - fans["home_win_pct"]
            chance = 1.96 * sqrt(sum(r["home_win_pct"] * (100 - r["home_win_pct"]) / r["matches"] for r in (fans, empty)))
            word = "fell" if change < 0 else "rose"
            verdict = ("small enough to be chance" if abs(change) <= chance else
                       "only just more than chance explains" if abs(change) < 1.25 * chance else "more than chance alone explains")
            lines.append(f"In the {LEAGUE_NAMES[league]} the home win rate {word} from {fans['home_win_pct']} % with fans to "
                         f"{empty['home_win_pct']} % without ({change:+.1f} points, {verdict}).")
    return " ".join(lines)


def write_report(engine):
    with engine.connect() as conn:
        def read(query):
            return pd.read_sql(text(query), conn)

        note = read("SELECT meta_value FROM app_meta WHERE meta_key = 'source_note'")["meta_value"].iloc[0]
        status = read("SELECT * FROM season_status ORDER BY 1, 2")
        params = read("SELECT param_name, param_value FROM model_param").set_index("param_name")["param_value"]
        metrics = read("SELECT * FROM model_metric WHERE season_start_year = 0")
        by_season = read("""SELECT season_start_year,
                                   MAX(brier_score) FILTER (WHERE model_name = 'elo') AS elo,
                                   MAX(brier_score) FILTER (WHERE model_name = 'poisson') AS poisson,
                                   MAX(brier_score) FILTER (WHERE model_name = 'baseline') AS baseline
                            FROM model_metric WHERE league_shortcut = 'all' AND season_start_year > 0
                            GROUP BY 1 ORDER BY 1""")
        calibration = read("""SELECT bucket * 10 || '-' || (bucket + 1) * 10 || ' %' AS predicted, n_predictions,
                                     ROUND(100 * mean_predicted, 1) AS mean_predicted_pct,
                                     ROUND(100 * observed_share, 1) AS really_happened_pct
                              FROM model_calibration WHERE model_name = 'elo' AND outcome = 'all' ORDER BY bucket""")
        sims = read("""SELECT as_of_matchday AS after_matchday,
                              ROUND(MAX(brier_score) FILTER (WHERE question = 'title'), 4) AS title,
                              ROUND(MAX(brier_score) FILTER (WHERE question = 'top4'), 4) AS top_4,
                              ROUND(MAX(brier_score) FILTER (WHERE question = 'relegation'), 4) AS relegation
                       FROM mart_sim_accuracy WHERE as_of_matchday IN (0, 10, 17, 24, 30) GROUP BY 1 ORDER BY 1""")
        promoted = read("""SELECT COUNT(*)::INT AS matches, ROUND(AVG(expected_points), 2) AS expected, ROUND(AVG(points), 2) AS real
                           FROM mart_team_match tm
                           WHERE league_shortcut = 'bl1' AND season_start_year >= 2019 AND matchday <= 10
                             AND EXISTS (SELECT 1 FROM mart_league_table p WHERE p.league_shortcut = 'bl2'
                                         AND p.season_start_year = tm.season_start_year - 1 AND p.team_id = tm.team_id)""").iloc[0]
        luck = read("""SELECT league_shortcut, season_start_year, team_name, points, expected_points, difference
                       FROM mart_expected_points WHERE season_start_year >= 2019 ORDER BY difference DESC""")
        log = read("""SELECT run_id, pipeline_step, TO_CHAR(started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS started_utc, status,
                             ROUND(EXTRACT(EPOCH FROM finished_at - started_at)::NUMERIC, 1) AS seconds, rows_extracted, rows_loaded
                      FROM etl_run_log WHERE status <> 'RUNNING' ORDER BY run_id DESC LIMIT 8""")
        checks = read("""SELECT rule_name, table_name, severity, CASE WHEN passed THEN 'pass' ELSE 'fail' END AS result, failed_rows
                         FROM dq_results WHERE run_id = (SELECT MAX(run_id) FROM dq_results) ORDER BY check_id""")
        bench = read("SELECT setup, ROUND(median_ms, 1) AS median_ms FROM index_benchmark ORDER BY step_no")
        exceptions = read("SELECT exception_type, COUNT(*) AS n FROM validation_exception GROUP BY 1").set_index("exception_type")["n"]
        validated = read("SELECT COUNT(*) AS n FROM table_validation")["n"].iloc[0]
        home = _home_advantage(read)

    score = metrics.set_index(["model_name", "league_shortcut"])["brier_score"].astype(float)
    gain = {lg: 100 * (1 - score["elo", lg] / score["baseline", lg]) for lg in ("all", "bl1", "bl2") if ("elo", lg) in score.index}
    goals = run_query(engine, "12")
    mismatch = 100 * goals["mismatches"].sum() / goals["matches"].sum()
    unbeaten = run_query(engine, "13").iloc[0]
    halftime = run_query(engine, "5a").set_index("league_shortcut")
    lowest = run_query(engine, "2").query("lowest_home_win_rank == 1").groupby("league_shortcut").first()
    favourite = run_query(engine, "17").query("season_start_year == 'all'")
    late = run_query(engine, "7")
    attendance = run_query(engine, "9b")
    correlation = run_query(engine, "15")["correlation_all_teams"]
    incomplete = status[~status["is_complete"]]
    diff = int(exceptions.get("differs_from_api_table", 0))

    if validated:
        validation_text = (f"I compared {validated} team-seasons with the API table. {diff} of them have different points."
                           + (" The reasons:\n\n" + markdown_table(run_query(engine, "11a")) if diff else ""))
    else:
        validation_text = "The official tables are not loaded in this run, so there is nothing to compare yet."

    if len(attendance):
        attendance_text = ("Attendance and home points, once over all matches and once within each club:\n\n" + markdown_table(attendance)
                           + "\n\nThe second number is the fair one. Big clubs have big stadiums and better teams, "
                             "so the plain correlation mostly measures club size.")
    else:
        attendance_text = "Attendance is not loaded in this run, so query 9 has no rows yet."

    top, low = luck.iloc[0], luck.iloc[-1]
    parts = f"""# Bundesliga Match Intelligence: project report

Numbers in this file are written by `src/report.py` at the end of every pipeline run. Last run: {datetime.now(timezone.utc):%d %B %Y, %H:%M} UTC.
{f'{chr(10)}> **Data note:** {note}{chr(10)}' if note else ''}
## The short version

- The database holds {int(status['matches'].sum()):,} matches from {len(status)} league-seasons. {int(status['is_complete'].sum())} of them are complete.
- On the test seasons (2019/20 onwards) the Elo model has a Brier score of **{score['elo', 'all']:.3f}**. Always using the historical averages gives {score['baseline', 'all']:.3f}. That is {gain['all']:.1f} % better.
- The model is clearly more useful in the Bundesliga ({gain.get('bl1', 0):.1f} % better than the baseline) than in the 2. Bundesliga ({gain.get('bl2', 0):.1f} %).
- {_home_sentence(home)}
- A team that leads at halftime wins {halftime.loc['bl1', 'leader_won_pct']} % of the time in the Bundesliga.

## Workflow

1. **Extract.** One call per league and season for the matches and one for the official table. Every response is saved to `data/raw` before anything else happens, with one second between calls.
2. **Transform.** The nested JSON becomes flat tables. Rows the database could not accept go to `etl_reject` with a reason.
3. **Load.** Upserts on the API ids. The goals of a match are deleted and inserted again in one transaction, because volunteers edit them.
4. **Validate.** Our points against the API table.
5. **Model.** Fit, rate, predict, score.
6. **Simulate.** {N_SIMS:,} simulations per matchday of every test season.
7. **Quality rules.** {len(checks)} rules. A failed ERROR rule stops the run here and the app keeps its old tables.
8. **Marts.** Materialized views, index benchmark, answers to all SQL questions, snapshot for the app and this report.

The schema is in [er_diagram.md](er_diagram.md), every column is explained in [data_dictionary.md](data_dictionary.md).

## Is the data right?

{'All league-seasons are complete: 306 matches, all finished.' if incomplete.empty else 'These league-seasons are not complete:' + chr(10) + chr(10) + markdown_table(incomplete)}

{validation_text}

**The official table is not fully official.** `getbltable` is calculated from the results, so it knows nothing about points deductions. SV Sandhausen has 43 points there for 2015/16 but finished with 40. A check against the API alone would report "no difference" and miss that. I keep the known deductions in `config/points_deductions.csv` and list them separately:

{markdown_table(run_query(engine, '11b'))}

**Goals.** In {mismatch:.1f} % of all matches the number of goal rows is not the same as the final score. The main cause is missing entries, not wrong ones: {int(goals['no_goal_rows'].sum()):,} matches have no goal rows at all, {int(goals['some_goals_missing'].sum()):,} have some goals missing and only {int(goals['too_many_goals'].sum()):,} have too many. This matters for the scorer list, the comebacks and the late goals, because they can only use matches where somebody typed in the goals. Tables, Elo and simulations use the final score and are not affected.

## What the matches say

**Home advantage.** Matches without spectators against all others (the margin is the 95 % range from chance alone):

{markdown_table(home)}

The season with the lowest home win rate is {season_name(lowest.loc['bl1', 'season_start_year'])} in the Bundesliga ({lowest.loc['bl1', 'home_win_pct']} %) and {season_name(lowest.loc['bl2', 'season_start_year'])} in the 2. Bundesliga ({lowest.loc['bl2', 'home_win_pct']} %). Season values jump by several points from year to year, so one season proves little, and "no fans" also came with a packed calendar and more substitutions.

{attendance_text}

**Halftime.**

{markdown_table(run_query(engine, '5a'))}

**Late goals.** {len(late):,} goals after minute 85 changed the result, {int((late['effect'] == 'Equaliser').sum()):,} of them were equalisers.

**Longest unbeaten run.** {unbeaten['team_name']} with {unbeaten['unbeaten_matches']} matches, from {unbeaten['first_match']} to {unbeaten['last_match']}.

**Promotion.** The Elo rating at the end of a 2. Bundesliga season hardly tells how many points a promoted team will get in the Bundesliga. The correlation is {correlation.iloc[0] if len(correlation) else 'not available'}.

**Lucky and unlucky.** Since 2019/20 {top.team_name} ({top.league_shortcut}, {season_name(top.season_start_year)}) got the most points above expectation: {top.points} instead of {top.expected_points}. At the other end is {low.team_name} ({low.league_shortcut}, {season_name(low.season_start_year)}) with {low.points} instead of {low.expected_points}. "Lucky" is not the whole story, a big plus can also mean the team was better than its old rating.

## The model

**Elo.** Every league has its own pool with an average of 1500. K is {params['elo_k']:.1f} and home advantage is worth {params['elo_home_bonus']:.0f} rating points. Both were fitted on 2010/11 to 2018/19 and then frozen. The first season only warms up the ratings and does not count in the fit.

**From rating to probability.** An ordered logit turns the rating gap into win, draw and loss. A Poisson model turns the same gap into goals, which gives scorelines and drives the season simulation.

**No leakage.** The rating before a match is saved before the result is read. A pytest changes a result and checks that no earlier rating moves, and a quality rule checks the same chain in SQL after every run.

### Test seasons, never used for fitting

Brier score, lower is better:

{markdown_table(by_season)}

Predicted against real, Elo model, all three outcomes together:

{markdown_table(calibration)}

Elo and Poisson are practically tied ({score['elo', 'all']:.4f} and {score['poisson', 'all']:.4f}). The favourite wins {favourite['favourite_won_pct'].iloc[0]} % of the matches in the Bundesliga test seasons. Always picking the home team is right in {favourite['always_home_pct'].iloc[0]} %.

### Season simulation

Brier score of the simulated chances after a given matchday, lower is better. Giving every team the same chance scores 0.052 for the title, 0.173 for the top 4 and 0.139 for relegation.

{markdown_table(sims)}

### Where it works

- The probabilities can be taken at face value: when the model says 60 to 70 %, it happens about that often.
- Title and top 4 become predictable early. The simulation beats the equal-chance guess clearly from the first matchdays.

### Where it does not

- **Draws.** A draw is almost never the most likely result, so the model never "calls" one, although about every fourth match ends in one.
- **2. Bundesliga.** The teams are close together and change every year. The gain over the baseline is small there.
- **Relegation before the season.** Without matches the model barely beats the equal-chance guess.
- **Promoted teams.** The rule "start at the league average" flatters them. In their first 10 matchdays they were expected to get {promoted.expected} points per match and got {promoted.real}.
- **Changing home advantage.** The home bonus comes from 2010 to 2018. If home advantage shrinks later, home wins are predicted a bit too often.
- **What Elo cannot see.** Injuries, transfers and new coaches only show up after the results do. In the simulation a team keeps its rating until the end of the season, so the chances are a little too sure of themselves.

## Performance proof

The rolling form query (Q14), median of several `EXPLAIN ANALYZE` runs:

{markdown_table(bench)}

The full plans are in [explain_analyze.md](explain_analyze.md).

## Problems on the way

- **Result types.** `matchResults` is a list with halftime and final score. The order is not guaranteed, so the parser goes by `resultTypeID` (2 = final, 1 = halftime). In the 2. Bundesliga 2010/11 every id is 0, so 306 matches had no score at first. For those the parser reads the name ("Endergebnis").
- **Clubs with two ids.** Hoffenheim, Aue and Würzburg have a second team id in some seasons. The Elo rating started again at 1500 and unbeaten runs were cut in two. `config/team_aliases.csv` maps them back to one club.
- **Impossible values.** One match in Köln had 450,000 spectators, a zero too many. Some goal lists were typed in for the wrong team, which looked like a big comeback. Such rows are removed or left out, and logged.
- **Time zones.** The kickoff comes in UTC, but `lastUpdateDateTime` is German local time without saying so.
- **Player names.** The same scorer appears as "Julian Brandt" and "J. Brandt" within one season. Grouping by first letter and surname fixes the scorer lists.
- **Empty columns.** If nobody entered attendance, the staging column arrives as text and the upsert fails. The helper now casts to the target type.
- **Elo drift.** Three weak teams leave the Bundesliga every year and three average ones come in. The pool average would climb and old ratings could not be compared with new ones. The ratings of the teams that stay are shifted back to 1500 before each season.
- **Postponed matches.** "After matchday 20" is defined by time, not by the number. A postponed match is still open on that evening, so the simulation has to play it.

## Pipeline evidence

Last run in `etl_run_log` (the publish step is still running while this file is written):

{markdown_table(log)}

`dq_results` of the same run:

{markdown_table(checks)}
"""
    DOCS_DIR.mkdir(exist_ok=True)
    (DOCS_DIR / "report.md").write_text(parts, encoding="utf-8")

    _update_readme(f"""| | Elo model | Historical averages |
|---|---|---|
| Brier score, both leagues | **{score['elo', 'all']:.3f}** | {score['baseline', 'all']:.3f} |
| Bundesliga | **{score['elo', 'bl1']:.3f}** | {score['baseline', 'bl1']:.3f} |
| 2. Bundesliga | **{score['elo', 'bl2']:.3f}** | {score['baseline', 'bl2']:.3f} |

- {int(status['matches'].sum()):,} matches, {int(status['is_complete'].sum())} of {len(status)} league-seasons complete.
- {_home_sentence(home)}
- {unbeaten['team_name']} had the longest unbeaten run: {unbeaten['unbeaten_matches']} matches.
{f"{chr(10)}_{note}_" if note else ""}""")


def _update_readme(block):
    """Put the current results between the two markers in README.md."""
    path = ROOT / "README.md"
    start, end = "<!-- results:start -->", "<!-- results:end -->"
    if not path.exists():
        return
    content = path.read_text(encoding="utf-8")
    if start in content and end in content:
        before, after = content.split(start)[0], content.split(end)[1]
        path.write_text(f"{before}{start}\n{block.strip()}\n{end}{after}", encoding="utf-8")
