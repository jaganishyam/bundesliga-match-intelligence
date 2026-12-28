# Data dictionary

`season_start_year` 2024 always means the season 2024/25. All times are UTC.

## Dimensions

| Table | Column | Meaning | Source field |
|---|---|---|---|
| dim_league | league_shortcut | `bl1` or `bl2` | leagueShortcut |
| | league_name | Name without the season | leagueName |
| | tier | 1 or 2 | |
| dim_team | team_id | Club id, the same in every season | teamId |
| | team_name, short_name | Latest name in the data | teamName, shortName |
| | icon_url | Address of the club badge | teamIconUrl |
| dim_venue | venue_id | Stadium id | locationID |
| | city, stadium | Empty strings become NULL | locationCity, locationStadium |

## Facts

| Table | Column | Meaning | Source field |
|---|---|---|---|
| fact_match | match_id | Match id | matchID |
| | league_shortcut, season_start_year | League and season | request |
| | matchday | 1 to 34 | group.groupName, else groupOrderID |
| | kickoff_utc | Kickoff | matchDateTimeUTC |
| | home_team_id, away_team_id | The two clubs | team1, team2 |
| | home_goals_ht, away_goals_ht | Halftime score, NULL if not entered | matchResults, resultTypeID 1 |
| | home_goals_ft, away_goals_ft | Final score, NULL if not entered | matchResults, resultTypeID 2 |
| | is_finished | Match is over | matchIsFinished |
| | attendance | Spectators. NULL = not entered, 0 = none | numberOfViewers |
| | venue_id | Stadium, can be NULL | location |
| | last_update_utc | Last edit by a volunteer, converted from German time | lastUpdateDateTime |
| fact_goal | goal_id, match_id | Goal and its match | goalID |
| | minute | Minute, can be NULL | matchMinute |
| | scorer_id, scorer_name | Scorer, name is trimmed, can be NULL | goalGetterID, goalGetterName |
| | score_home_after, score_away_after | Score after this goal | scoreTeam1, scoreTeam2 |
| | is_penalty, is_own_goal, is_overtime | Kind of goal, is_overtime = added time | isPenalty, isOwnGoal, isOvertime |

## Validation

| Table | Column | Meaning |
|---|---|---|
| table_validation | official_points | Points from `getbltable`. Calculated by the API, without points deductions |
| | computed_points | Points rebuilt from fact_match |
| | points_diff | computed minus official |
| validation_exception | exception_type | `differs_from_api_table` or `points_deduction` |
| | points | Size of the difference or deduction |
| | reason, is_documented | Explanation, and whether the reason is really known |

## Model

| Table | Column | Meaning |
|---|---|---|
| elo_rating | rating_before | Rating before kickoff, used for the prediction |
| | rating_after | Rating after the match |
| | k_factor | K used for this match, including the goal-difference multiplier |
| match_prediction | model_name | `elo` (ordered logit), `poisson` (goal model) or `baseline` (historical averages) |
| | dataset | `train` = 2010/11 to 2018/19, `test` = later |
| | p_home, p_draw, p_away | Probabilities, they sum to 1 |
| model_param | param_name, param_value | Fitted parameters. Fitted in full mode only |
| model_metric | league_shortcut, season_start_year | `all` and 0 hold the totals |
| | brier_score, log_loss | On test matches, lower is better |
| model_calibration | bucket | 0 = 0 to 10 %, 9 = 90 to 100 % |
| | mean_predicted, observed_share | What the model said and what happened |
| sim_results | as_of_matchday | Last matchday played before the simulation, 0 = before the season |
| | expected_points | Mean final points over all simulations |
| | p_title, p_top4, p_relegation | Share of simulations in place 1, places 1 to 4, places 16 to 18 |

## Pipeline

| Table | Meaning |
|---|---|
| etl_run_log | One row per attempt of every pipeline step |
| dq_results | One row per quality rule and run |
| etl_reject | Rows that were not loaded (`match`, `goal`) or repaired (`repair`), with the reason |
| analysis_result | Saved answers of `03_analysis_queries.sql` |
| index_benchmark | Timings for query 18 |
| app_meta | Small settings for the app, for example a note about the data source |

## Views and materialized views

| Name | Meaning |
|---|---|
| fact_team_match | Two rows per match, one from each team's side, with points |
| goal_detail | Goals with the score before the goal and one spelling per scorer |
| season_status | Number of matches per season and whether it is complete |
| mart_team_match | fact_team_match with names, Elo and expected points |
| mart_league_table | Table after every matchday |
| mart_home_advantage | Results per season, with fans and behind closed doors |
| mart_goal_minutes | Goals per 15 minutes |
| mart_expected_points | Real points against expected points |
| mart_sim_accuracy | Brier score of the simulated chances per matchday |
| mart_comeback | Goals of the 15 biggest comebacks |
