-- Bundesliga Match Intelligence: the SQL analysis.
-- PostgreSQL 16. The pipeline runs this file and stores every answer in analysis_result.
-- season_start_year 2024 means the season 2024/25.

-- Q1. Champion of every season, rebuilt from the matches
-- 3 points for a win, 1 for a draw. Ranked by points, goal difference, goals scored.
WITH final_table AS (
    SELECT
        league_shortcut, season_start_year, team_id,
        SUM(points) AS points,
        SUM(goals_for - goals_against) AS goal_diff,
        SUM(goals_for) AS goals_for,
        RANK() OVER (
            PARTITION BY league_shortcut, season_start_year
            ORDER BY SUM(points) DESC, SUM(goals_for - goals_against) DESC, SUM(goals_for) DESC
        ) AS position
    FROM fact_team_match
    GROUP BY league_shortcut, season_start_year, team_id
)
SELECT f.league_shortcut, f.season_start_year, t.team_name AS champion, f.points, f.goal_diff, f.goals_for
FROM final_table f
JOIN dim_team t USING (team_id)
WHERE f.position = 1
ORDER BY f.league_shortcut, f.season_start_year;

-- Q2. Home win, draw and away win share per season
-- lowest_home_win_rank = 1 marks the season with the lowest home win rate of its league.
SELECT
    league_shortcut, season_start_year,
    ROUND(100.0 * AVG((home_goals_ft > away_goals_ft)::INT), 1) AS home_win_pct,
    ROUND(100.0 * AVG((home_goals_ft = away_goals_ft)::INT), 1) AS draw_pct,
    ROUND(100.0 * AVG((home_goals_ft < away_goals_ft)::INT), 1) AS away_win_pct,
    RANK() OVER (PARTITION BY league_shortcut ORDER BY AVG((home_goals_ft > away_goals_ft)::INT)) AS lowest_home_win_rank
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL
GROUP BY league_shortcut, season_start_year
ORDER BY league_shortcut, season_start_year;

-- Q3. Home win rate in empty stadiums (2020/21) against the seasons around it
-- 2020/21 only counts matches with attendance 0 or NULL.
SELECT
    league_shortcut,
    CASE season_start_year WHEN 2018 THEN '2018/19 (two seasons before)' WHEN 2019 THEN '2019/20 (before)'
         WHEN 2020 THEN '2020/21 without fans' ELSE '2021/22 (after)' END AS period,
    COUNT(*) AS matches,
    ROUND(100.0 * AVG((home_goals_ft > away_goals_ft)::INT), 1) AS home_win_pct,
    ROUND(AVG(home_goals_ft - away_goals_ft), 2) AS avg_home_goal_diff
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL
  AND season_start_year BETWEEN 2018 AND 2021
  AND (season_start_year <> 2020 OR COALESCE(attendance, 0) = 0)
GROUP BY league_shortcut, season_start_year
ORDER BY league_shortcut, season_start_year;

-- Q4a. Goals per match in every season
SELECT
    league_shortcut, season_start_year,
    SUM(home_goals_ft + away_goals_ft) AS goals,
    ROUND(AVG(home_goals_ft + away_goals_ft), 2) AS goals_per_match
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL
GROUP BY league_shortcut, season_start_year
ORDER BY league_shortcut, season_start_year;

-- Q4b. Goals by 15-minute bucket
-- Added time belongs to the last bucket of its half. Goals without a minute are left out.
SELECT
    CASE WHEN minute <= 15 THEN '01-15' WHEN minute <= 30 THEN '16-30' WHEN minute <= 45 THEN '31-45+'
         WHEN minute <= 60 THEN '46-60' WHEN minute <= 75 THEN '61-75' ELSE '76-90+' END AS minute_bucket,
    COUNT(*) AS goals,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS share_pct
FROM fact_goal
WHERE minute >= 1
GROUP BY 1
ORDER BY 1;

-- Q5a. What a halftime lead is worth
SELECT
    league_shortcut,
    COUNT(*) AS matches_with_halftime_lead,
    ROUND(100.0 * AVG((SIGN(home_goals_ft - away_goals_ft) = SIGN(home_goals_ht - away_goals_ht))::INT), 1) AS leader_won_pct,
    ROUND(100.0 * AVG((home_goals_ft = away_goals_ft)::INT), 1) AS draw_pct,
    ROUND(100.0 * AVG((SIGN(home_goals_ft - away_goals_ft) = -SIGN(home_goals_ht - away_goals_ht))::INT), 1) AS turned_around_pct
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND home_goals_ht <> away_goals_ht
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q5b. Matches won by the team that was behind at halftime
SELECT
    m.league_shortcut, m.season_start_year, m.matchday, h.team_name AS home_team, a.team_name AS away_team,
    m.home_goals_ht || ':' || m.away_goals_ht AS halftime,
    m.home_goals_ft || ':' || m.away_goals_ft AS final_score,
    CASE WHEN m.home_goals_ft > m.away_goals_ft THEN h.team_name ELSE a.team_name END AS winner
FROM fact_match m
JOIN dim_team h ON h.team_id = m.home_team_id
JOIN dim_team a ON a.team_id = m.away_team_id
WHERE m.is_finished
  AND (m.home_goals_ht - m.away_goals_ht) * (m.home_goals_ft - m.away_goals_ft) < 0
ORDER BY ABS(m.home_goals_ht - m.away_goals_ht) DESC, m.kickoff_utc DESC;

-- Q6. Biggest comebacks: at least two goals behind and still won
-- Uses the running score in fact_goal, so matches without goal rows cannot appear.
-- The goal list must end with the real final score, some lists were typed in the wrong way round.
WITH worst_moment AS (
    SELECT match_id,
           MAX(score_away_after - score_home_after) AS home_deficit,
           MAX(score_home_after - score_away_after) AS away_deficit,
           MAX(score_home_after) AS last_home, MAX(score_away_after) AS last_away
    FROM fact_goal
    GROUP BY match_id
)
SELECT
    CASE WHEN m.home_goals_ft > m.away_goals_ft THEN w.home_deficit ELSE w.away_deficit END AS goals_behind,
    CASE WHEN m.home_goals_ft > m.away_goals_ft THEN h.team_name ELSE a.team_name END AS winner,
    m.league_shortcut, m.season_start_year, m.matchday, h.team_name AS home_team, a.team_name AS away_team,
    m.home_goals_ft || ':' || m.away_goals_ft AS final_score
FROM fact_match m
JOIN worst_moment w USING (match_id)
JOIN dim_team h ON h.team_id = m.home_team_id
JOIN dim_team a ON a.team_id = m.away_team_id
WHERE w.last_home = m.home_goals_ft AND w.last_away = m.away_goals_ft
  AND ((m.home_goals_ft > m.away_goals_ft AND w.home_deficit >= 2)
    OR (m.home_goals_ft < m.away_goals_ft AND w.away_deficit >= 2))
ORDER BY goals_behind DESC, m.kickoff_utc DESC;

-- Q7. Late drama: goals after minute 85 that changed the result
-- The result changed when the sign of the goal difference is different before and after the goal.
SELECT
    m.league_shortcut, m.season_start_year, m.matchday, h.team_name AS home_team, a.team_name AS away_team,
    g.minute, g.is_overtime, g.scorer_name,
    g.score_home_before || ':' || g.score_away_before AS score_before,
    g.score_home_after || ':' || g.score_away_after AS score_after,
    CASE WHEN g.score_home_after = g.score_away_after THEN 'Equaliser' ELSE 'Goal for the lead' END AS effect
FROM goal_detail g
JOIN fact_match m USING (match_id)
JOIN dim_team h ON h.team_id = m.home_team_id
JOIN dim_team a ON a.team_id = m.away_team_id
WHERE g.minute > 85
  AND SIGN(g.score_home_before - g.score_away_before) <> SIGN(g.score_home_after - g.score_away_after)
ORDER BY m.kickoff_utc DESC, g.goal_no;

-- Q8. Top 10 scorers per season and their share of penalties
-- Own goals are left out. scorer_key merges "Thomas Müller" and "T. Müller".
WITH scorers AS (
    SELECT
        m.league_shortcut, m.season_start_year, g.scorer_key,
        MAX(g.scorer_name) AS scorer,
        COUNT(*) AS goals,
        COUNT(*) FILTER (WHERE g.is_penalty) AS penalties,
        ROW_NUMBER() OVER (
            PARTITION BY m.league_shortcut, m.season_start_year
            ORDER BY COUNT(*) DESC, COUNT(*) FILTER (WHERE g.is_penalty), g.scorer_key
        ) AS place
    FROM goal_detail g
    JOIN fact_match m USING (match_id)
    WHERE NOT g.is_own_goal AND g.scorer_key IS NOT NULL
    GROUP BY m.league_shortcut, m.season_start_year, g.scorer_key
)
SELECT league_shortcut, season_start_year, place, scorer, goals, penalties,
       ROUND(100.0 * penalties / goals, 1) AS penalty_share_pct
FROM scorers
WHERE place <= 10
ORDER BY league_shortcut, season_start_year DESC, place;

-- Q9a. Average attendance per stadium
-- Only matches with spectators, at least 10 of them. "Signal-Iduna-Park" and "Signal Iduna Park" are one stadium.
SELECT MAX(v.stadium) AS stadium, v.city, COUNT(*) AS matches, ROUND(AVG(m.attendance)) AS avg_attendance, MAX(m.attendance) AS highest
FROM fact_match m
JOIN dim_venue v USING (venue_id)
WHERE m.attendance > 0
GROUP BY REPLACE(v.stadium, '-', ' '), v.city
HAVING COUNT(*) >= 10
ORDER BY avg_attendance DESC;

-- Q9b. Correlation between attendance and home points
-- within_club removes the club effect: big clubs have big stadiums and good teams.
WITH base AS (
    SELECT
        m.league_shortcut, tm.points, m.attendance,
        m.attendance - AVG(m.attendance) OVER club AS attendance_vs_own_avg,
        tm.points - AVG(tm.points) OVER club AS points_vs_own_avg
    FROM fact_match m
    JOIN fact_team_match tm ON tm.match_id = m.match_id AND tm.is_home
    WHERE m.attendance > 0
    WINDOW club AS (PARTITION BY m.league_shortcut, m.home_team_id)
)
SELECT league_shortcut, COUNT(*) AS matches,
       ROUND(CORR(attendance, points)::NUMERIC, 3) AS correlation,
       ROUND(CORR(attendance_vs_own_avg, points_vs_own_avg)::NUMERIC, 3) AS correlation_within_club
FROM base
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q10. The matchdays with the most goals
SELECT league_shortcut, season_start_year, matchday,
       SUM(home_goals_ft + away_goals_ft) AS goals, COUNT(*) AS matches,
       ROUND(AVG(home_goals_ft + away_goals_ft), 2) AS goals_per_match
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL
GROUP BY league_shortcut, season_start_year, matchday
ORDER BY goals DESC, season_start_year
LIMIT 10;

-- Q11a. Team-seasons where our points differ from the API table, with the reason
SELECT v.league_shortcut, v.season_start_year, t.team_name, v.official_points, v.computed_points, v.points_diff,
       COALESCE(e.reason, 'not explained yet') AS reason
FROM table_validation v
JOIN dim_team t USING (team_id)
LEFT JOIN validation_exception e
       ON e.league_shortcut = v.league_shortcut AND e.season_start_year = v.season_start_year
      AND e.team_id = v.team_id AND e.exception_type = 'differs_from_api_table'
WHERE v.points_diff <> 0
ORDER BY v.season_start_year, v.league_shortcut, t.team_name;

-- Q11b. Points deductions the API table does not know about
-- getbltable is calculated from results, so these teams show a difference of 0 above.
SELECT e.league_shortcut, e.season_start_year, t.team_name,
       SUM(tm.points) AS points_from_matches, SUM(tm.points) + e.points AS real_final_points, e.reason
FROM validation_exception e
JOIN dim_team t USING (team_id)
JOIN fact_team_match tm
  ON tm.team_id = e.team_id AND tm.league_shortcut = e.league_shortcut AND tm.season_start_year = e.season_start_year
WHERE e.exception_type = 'points_deduction'
GROUP BY e.league_shortcut, e.season_start_year, t.team_name, e.points, e.reason
ORDER BY e.season_start_year;

-- Q12. Do the goal rows add up to the final score?
-- 0:0 matches are correct without goal rows. "no goal rows" means nobody entered the scorers.
WITH counted AS (
    SELECT m.match_id, m.league_shortcut, m.season_start_year,
           m.home_goals_ft + m.away_goals_ft AS final_goals, COUNT(g.goal_id) AS goal_rows
    FROM fact_match m
    LEFT JOIN fact_goal g USING (match_id)
    WHERE m.is_finished AND m.home_goals_ft IS NOT NULL
    GROUP BY m.match_id
)
SELECT
    league_shortcut, season_start_year, COUNT(*) AS matches,
    COUNT(*) FILTER (WHERE goal_rows <> final_goals) AS mismatches,
    ROUND(100.0 * COUNT(*) FILTER (WHERE goal_rows <> final_goals) / COUNT(*), 1) AS mismatch_pct,
    COUNT(*) FILTER (WHERE goal_rows = 0 AND final_goals > 0) AS no_goal_rows,
    COUNT(*) FILTER (WHERE goal_rows BETWEEN 1 AND final_goals - 1) AS some_goals_missing,
    COUNT(*) FILTER (WHERE goal_rows > final_goals) AS too_many_goals
FROM counted
GROUP BY league_shortcut, season_start_year
ORDER BY league_shortcut, season_start_year;

-- Q13. Longest unbeaten run of every team, across seasons
-- Gaps and islands: match number minus number within the same result type stays constant during a run.
-- Seasons spent outside the two leagues are not in the data and do not end a run.
WITH numbered AS (
    SELECT team_id, kickoff_utc, points > 0 AS unbeaten,
           ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY kickoff_utc, match_id)
         - ROW_NUMBER() OVER (PARTITION BY team_id, points > 0 ORDER BY kickoff_utc, match_id) AS island
    FROM fact_team_match
),
runs AS (
    SELECT team_id, COUNT(*) AS matches, MIN(kickoff_utc)::DATE AS first_match, MAX(kickoff_utc)::DATE AS last_match
    FROM numbered
    WHERE unbeaten
    GROUP BY team_id, island
),
longest AS (
    SELECT DISTINCT ON (team_id) * FROM runs ORDER BY team_id, matches DESC, first_match
)
SELECT t.team_name, l.matches AS unbeaten_matches, l.first_match, l.last_match
FROM longest l
JOIN dim_team t USING (team_id)
ORDER BY l.matches DESC, t.team_name;

-- Q14. Rolling form: points from the last 5 matches
-- The table shows the latest value per team, the full series is in the inner query.
WITH form AS (
    SELECT
        team_id, league_shortcut, season_start_year, kickoff_utc,
        SUM(points) OVER last_five AS points_last_5,
        COUNT(*) OVER last_five AS matches_in_window,
        ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY kickoff_utc DESC, match_id DESC) AS newest
    FROM fact_team_match
    WINDOW last_five AS (PARTITION BY team_id ORDER BY kickoff_utc, match_id ROWS BETWEEN 4 PRECEDING AND CURRENT ROW)
)
SELECT t.team_name, f.league_shortcut, f.season_start_year, f.kickoff_utc::DATE AS last_match, f.points_last_5
FROM form f
JOIN dim_team t USING (team_id)
WHERE f.newest = 1 AND f.matches_in_window = 5
ORDER BY f.season_start_year DESC, f.points_last_5 DESC, t.team_name;

-- Q15. Promoted teams: Elo in bl2 before promotion against the first season in bl1
WITH team_season AS (
    SELECT league_shortcut, season_start_year, team_id, SUM(points) AS points
    FROM fact_team_match
    GROUP BY league_shortcut, season_start_year, team_id
),
last_rating AS (
    SELECT DISTINCT ON (m.season_start_year, e.team_id) m.season_start_year, e.team_id, e.rating_after
    FROM elo_rating e
    JOIN fact_match m USING (match_id)
    WHERE m.league_shortcut = 'bl2'
    ORDER BY m.season_start_year, e.team_id, m.kickoff_utc DESC
),
promoted AS (
    SELECT up.season_start_year, up.team_id, ROUND(r.rating_after) AS elo_before_promotion, up.points AS first_season_points
    FROM team_season up
    JOIN last_rating r ON r.team_id = up.team_id AND r.season_start_year = up.season_start_year - 1
    WHERE up.league_shortcut = 'bl1'
)
SELECT p.season_start_year, t.team_name, p.elo_before_promotion, p.first_season_points,
       ROUND(CORR(p.elo_before_promotion, p.first_season_points) OVER ()::NUMERIC, 2) AS correlation_all_teams
FROM promoted p
JOIN dim_team t USING (team_id)
ORDER BY p.elo_before_promotion DESC;

-- Q16a. The 10 highest Elo ratings ever reached
SELECT t.team_name, m.league_shortcut, ROUND(e.rating_after) AS elo, m.kickoff_utc::DATE AS match_date
FROM elo_rating e
JOIN fact_match m USING (match_id)
JOIN dim_team t USING (team_id)
ORDER BY e.rating_after DESC
LIMIT 10;

-- Q16b. Highest rating of each club, top 10
-- The first list is mostly one club, so here every club counts once. bl1 only.
SELECT team_name, elo, match_date
FROM (
    SELECT DISTINCT ON (e.team_id) t.team_name, ROUND(e.rating_after) AS elo, m.kickoff_utc::DATE AS match_date
    FROM elo_rating e
    JOIN fact_match m USING (match_id)
    JOIN dim_team t USING (team_id)
    WHERE m.league_shortcut = 'bl1'
    ORDER BY e.team_id, e.rating_after DESC
) best
ORDER BY elo DESC
LIMIT 10;

-- Q17. How often the Elo favourite won in the test seasons
-- Favourite = higher chance to win, so home advantage is already included.
SELECT
    COALESCE(m.league_shortcut, 'both') AS league_shortcut,
    COALESCE(m.season_start_year::TEXT, 'all') AS season_start_year, COUNT(*) AS matches,
    ROUND(100.0 * AVG((CASE WHEN p.p_home >= p.p_away THEN m.home_goals_ft > m.away_goals_ft
                            ELSE m.away_goals_ft > m.home_goals_ft END)::INT), 1) AS favourite_won_pct,
    ROUND(100.0 * AVG((m.home_goals_ft = m.away_goals_ft)::INT), 1) AS draw_pct,
    ROUND(100.0 * AVG((m.home_goals_ft > m.away_goals_ft)::INT), 1) AS always_home_pct
FROM match_prediction p
JOIN fact_match m USING (match_id)
WHERE p.model_name = 'elo' AND p.dataset = 'test'
GROUP BY ROLLUP (m.league_shortcut, m.season_start_year)
ORDER BY m.league_shortcut NULLS LAST, m.season_start_year NULLS LAST;

-- Q18. Rolling form query before and after the index
-- Measured by src/benchmark.py with EXPLAIN ANALYZE. Full plans: docs/explain_analyze.md
SELECT step_no, setup, median_ms, ROUND(MAX(median_ms) OVER () / median_ms, 1) AS times_faster
FROM index_benchmark
ORDER BY step_no;
