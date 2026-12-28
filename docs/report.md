# Bundesliga Match Intelligence: project report

Numbers in this file are written by `src/report.py` at the end of every pipeline run. Last run: 28 December 2026, 10:49 UTC.

## The short version

- The database holds 9,792 matches from 32 league-seasons. 32 of them are complete.
- On the test seasons (2019/20 onwards) the Elo model has a Brier score of **0.618**. Always using the historical averages gives 0.651. That is 5.1 % better.
- The model is clearly more useful in the Bundesliga (8.0 % better than the baseline) than in the 2. Bundesliga (2.3 %).
- In the Bundesliga the home win rate fell from 45.2 % with fans to 39.2 % without (-6.0 points, only just more than chance explains). In the 2. Bundesliga the home win rate rose from 43.3 % with fans to 44.1 % without (+0.8 points, small enough to be chance).
- A team that leads at halftime wins 75.5 % of the time in the Bundesliga.

## Workflow

1. **Extract.** One call per league and season for the matches and one for the official table. Every response is saved to `data/raw` before anything else happens, with one second between calls.
2. **Transform.** The nested JSON becomes flat tables. Rows the database could not accept go to `etl_reject` with a reason.
3. **Load.** Upserts on the API ids. The goals of a match are deleted and inserted again in one transaction, because volunteers edit them.
4. **Validate.** Our points against the API table.
5. **Model.** Fit, rate, predict, score.
6. **Simulate.** 10,000 simulations per matchday of every test season.
7. **Quality rules.** 20 rules. A failed ERROR rule stops the run here and the app keeps its old tables.
8. **Marts.** Materialized views, index benchmark, answers to all SQL questions, snapshot for the app and this report.

The schema is in [er_diagram.md](er_diagram.md), every column is explained in [data_dictionary.md](data_dictionary.md).

## Is the data right?

All league-seasons are complete: 306 matches, all finished.

I compared 270 team-seasons with the API table. 0 of them have different points.

**The official table is not fully official.** `getbltable` is calculated from the results, so it knows nothing about points deductions. SV Sandhausen has 43 points there for 2015/16 but finished with 40. A check against the API alone would report "no difference" and miss that. I keep the known deductions in `config/points_deductions.csv` and list them separately:

| league | season | team name | points from matches | real final points | reason |
|---|---|---|---|---|---|
| bl2 | 2010/11 | DSC Arminia Bielefeld | 20 | 17 | 3 points deducted. Used money from the DFL security fund. Not part of the OpenLigaDB table. |
| bl2 | 2010/11 | TSV 1860 München | 52 | 50 | 2 points deducted. Licensing rules broken (DFL). Not part of the OpenLigaDB table. |
| bl2 | 2014/15 | VfR Aalen | 33 | 31 | 2 points deducted. Licensing conditions not met (DFL). Not part of the OpenLigaDB table. |
| bl2 | 2015/16 | SV Sandhausen | 43 | 40 | 3 points deducted. Licensing conditions not met (DFL). Not part of the OpenLigaDB table. |

**Goals.** In 3.7 % of all matches the number of goal rows is not the same as the final score. The main cause is missing entries, not wrong ones: 152 matches have no goal rows at all, 112 have some goals missing and only 103 have too many. This matters for the scorer list, the comebacks and the late goals, because they can only use matches where somebody typed in the goals. Tables, Elo and simulations use the final score and are not affected.

## What the matches say

**Home advantage.** Matches without spectators against all others (the margin is the 95 % range from chance alone):

| league | crowd | matches | home win pct | margin | home goal diff per match |
|---|---|---|---|---|---|
| bl1 | With fans | 4518 | 45.2 | ± 1.5 | 0.37 |
| bl1 | Closed doors | 378 | 39.2 | ± 4.9 | 0.16 |
| bl2 | With fans | 4520 | 43.3 | ± 1.4 | 0.29 |
| bl2 | Closed doors | 376 | 44.1 | ± 5.0 | 0.3 |

The season with the lowest home win rate is 2024/25 in the Bundesliga (38.6 %) and 2021/22 in the 2. Bundesliga (38.9 %). Season values jump by several points from year to year, so one season proves little, and "no fans" also came with a packed calendar and more substitutions.

Attendance and home points, once over all matches and once within each club:

| league | matches | correlation | correlation within club |
|---|---|---|---|
| bl1 | 1456 | 0.14 | -0.033 |
| bl2 | 1089 | 0.06 | -0.042 |

The second number is the fair one. Big clubs have big stadiums and better teams, so the plain correlation mostly measures club size.

**Halftime.**

| league | matches with halftime lead | leader won pct | draw pct | turned around pct |
|---|---|---|---|---|
| bl1 | 3002 | 75.5 | 16.4 | 8.1 |
| bl2 | 2742 | 71.7 | 20.2 | 8.0 |

**Late goals.** 1,149 goals after minute 85 changed the result, 546 of them were equalisers.

**Longest unbeaten run.** FC Bayern München with 53 matches, from 2012-11-03 to 2014-03-29.

**Promotion.** The Elo rating at the end of a 2. Bundesliga season hardly tells how many points a promoted team will get in the Bundesliga. The correlation is 0.01.

**Lucky and unlucky.** Since 2019/20 Bayer 04 Leverkusen (bl1, 2023/24) got the most points above expectation: 90 instead of 64.3. At the other end is SV Darmstadt 98 (bl1, 2023/24) with 17 instead of 37.3. "Lucky" is not the whole story, a big plus can also mean the team was better than its old rating.

## The model

**Elo.** Every league has its own pool with an average of 1500. K is 21.0 and home advantage is worth 75 rating points. Both were fitted on 2010/11 to 2018/19 and then frozen. The first season only warms up the ratings and does not count in the fit.

**From rating to probability.** An ordered logit turns the rating gap into win, draw and loss. A Poisson model turns the same gap into goals, which gives scorelines and drives the season simulation.

**No leakage.** The rating before a match is saved before the result is read. A pytest changes a result and checks that no earlier rating moves, and a quality rule checks the same chain in SQL after every run.

### Test seasons, never used for fitting

Brier score, lower is better:

| season | elo | poisson | baseline |
|---|---|---|---|
| 2019/20 | 0.62987 | 0.63065 | 0.65657 |
| 2020/21 | 0.616 | 0.61618 | 0.65126 |
| 2021/22 | 0.62575 | 0.6259 | 0.65168 |
| 2022/23 | 0.60763 | 0.60706 | 0.63986 |
| 2023/24 | 0.60041 | 0.60073 | 0.6477 |
| 2024/25 | 0.63809 | 0.63872 | 0.66294 |
| 2025/26 | 0.60489 | 0.60464 | 0.64605 |

Predicted against real, Elo model, all three outcomes together:

| predicted | n predictions | mean predicted pct | really happened pct |
|---|---|---|---|
| 0-10 % | 131 | 7.9 | 9.2 |
| 10-20 % | 1168 | 16.2 | 17.1 |
| 20-30 % | 6101 | 26.6 | 26.5 |
| 30-40 % | 2150 | 34.9 | 35.6 |
| 40-50 % | 1722 | 44.7 | 43.8 |
| 50-60 % | 988 | 54.3 | 52.8 |
| 60-70 % | 407 | 64.2 | 66.3 |
| 70-80 % | 149 | 74.1 | 76.5 |
| 80-90 % | 36 | 82.9 | 75.0 |

Elo and Poisson are practically tied (0.6175 and 0.6177). The favourite wins 51.8 % of the matches in the Bundesliga test seasons. Always picking the home team is right in 43.2 %.

### Season simulation

Brier score of the simulated chances after a given matchday, lower is better. Giving every team the same chance scores 0.052 for the title, 0.173 for the top 4 and 0.139 for relegation.

| after matchday | title | top 4 | relegation |
|---|---|---|---|
| 0 | 0.0397 | 0.1166 | 0.1366 |
| 10 | 0.0342 | 0.0794 | 0.0908 |
| 17 | 0.0278 | 0.0591 | 0.07 |
| 24 | 0.0177 | 0.0404 | 0.0673 |
| 30 | 0.012 | 0.0336 | 0.0348 |

### Where it works

- The probabilities can be taken at face value: when the model says 60 to 70 %, it happens about that often.
- Title and top 4 become predictable early. The simulation beats the equal-chance guess clearly from the first matchdays.

### Where it does not

- **Draws.** A draw is almost never the most likely result, so the model never "calls" one, although about every fourth match ends in one.
- **2. Bundesliga.** The teams are close together and change every year. The gain over the baseline is small there.
- **Relegation before the season.** Without matches the model barely beats the equal-chance guess.
- **Promoted teams.** The rule "start at the league average" flatters them. In their first 10 matchdays they were expected to get 1.3 points per match and got 0.85.
- **Changing home advantage.** The home bonus comes from 2010 to 2018. If home advantage shrinks later, home wins are predicted a bit too often.
- **What Elo cannot see.** Injuries, transfers and new coaches only show up after the results do. In the simulation a team keeps its rating until the end of the season, so the chances are a little too sure of themselves.

## Performance proof

The rolling form query (Q14), median of several `EXPLAIN ANALYZE` runs:

| setup | median ms |
|---|---|
| Before: view fact_team_match, sort needed | 26.1 |
| Materialized view without index | 19.6 |
| After: materialized view with covering index | 11.5 |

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

| run id | pipeline step | started utc | status | seconds | rows extracted | rows loaded |
|---|---|---|---|---|---|---|
| 8 | refresh_marts | 2026-12-28 10:49:39 | SUCCESS | 1.4 |  | 23 |
| 7 | quality_checks | 2026-12-28 10:49:38 | SUCCESS | 0.1 |  | 20 |
| 6 | simulate | 2026-12-28 10:48:13 | SUCCESS | 85.2 |  | 8820 |
| 5 | update_elo | 2026-12-28 10:48:07 | SUCCESS | 6.1 |  | 48960 |
| 4 | validate_table | 2026-12-28 10:48:07 | SUCCESS | 0.1 |  | 0 |
| 3 | load | 2026-12-28 10:48:00 | SUCCESS | 6.9 |  | 38102 |
| 2 | transform | 2026-12-28 10:48:00 | SUCCESS | 0.6 | 9792 |  |
| 1 | extract | 2026-12-28 10:48:00 | SUCCESS | 0.0 | 32 |  |

`dq_results` of the same run:

| rule name | table name | severity | result | failed rows |
|---|---|---|---|---|
| home and away team are different | fact_match | ERROR | pass | 0 |
| no negative scores | fact_match | ERROR | pass | 0 |
| kickoff is inside the season window (July to July) | fact_match | WARN | pass | 0 |
| every goal belongs to a match | fact_goal | ERROR | pass | 0 |
| no season has more than 306 matches | fact_match | ERROR | pass | 0 |
| every team plays 34 matches in a complete season | fact_match | ERROR | pass | 0 |
| Elo is never empty and stays between 1000 and 2200 | elo_rating | ERROR | pass | 0 |
| every played match has two Elo rows | elo_rating | ERROR | pass | 0 |
| no leakage: rating before a match = rating after the previous one | elo_rating | ERROR | pass | 0 |
| win, draw and loss probabilities sum to 1 | match_prediction | ERROR | pass | 0 |
| title chances sum to 1 per simulation | sim_results | ERROR | pass | 0 |
| relegation chances sum to 3 per simulation | sim_results | ERROR | pass | 0 |
| every past season is complete (306 finished matches) | fact_match | WARN | pass | 0 |
| finished matches have a final score | fact_match | WARN | pass | 0 |
| finished matches have a halftime score | fact_match | WARN | pass | 0 |
| halftime score is not higher than the final score | fact_match | WARN | pass | 0 |
| number of goal rows matches the final score | fact_goal | WARN | fail | 367 |
| points match the API table, or the reason is documented | table_validation | WARN | pass | 0 |
| every season has 18 rows in the API table | table_validation | WARN | fail | 17 |
| one club name belongs to one team id | dim_team | WARN | pass | 0 |
