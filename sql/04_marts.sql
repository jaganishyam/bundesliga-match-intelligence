-- Mart tables for the app. Rebuilt only after all ERROR quality rules passed.

DROP MATERIALIZED VIEW IF EXISTS mart_comeback, mart_sim_accuracy, mart_expected_points, mart_goal_minutes,
    mart_home_advantage, mart_league_table, mart_team_match;

-- Every match from each team's side, with names, Elo and expected points.
CREATE MATERIALIZED VIEW mart_team_match AS
SELECT
    tm.match_id, tm.league_shortcut, tm.season_start_year, tm.matchday, tm.kickoff_utc,
    tm.team_id, t.team_name, tm.opponent_id, o.team_name AS opponent_name,
    tm.is_home, tm.goals_for, tm.goals_against, tm.points,
    e.rating_before, e.rating_after,
    CASE WHEN tm.is_home THEN 3 * p.p_home + p.p_draw ELSE 3 * p.p_away + p.p_draw END AS expected_points
FROM fact_team_match tm
JOIN dim_team t ON t.team_id = tm.team_id
JOIN dim_team o ON o.team_id = tm.opponent_id
LEFT JOIN elo_rating e ON e.team_id = tm.team_id AND e.match_id = tm.match_id
LEFT JOIN match_prediction p ON p.match_id = tm.match_id AND p.model_name = 'elo';

CREATE UNIQUE INDEX idx_mart_team_match ON mart_team_match (team_id, kickoff_utc, match_id) INCLUDE (points);
CREATE INDEX idx_mart_team_match_season ON mart_team_match (league_shortcut, season_start_year);

-- League table as of every matchday of every season.
CREATE MATERIALIZED VIEW mart_league_table AS
WITH team_days AS (
    SELECT DISTINCT league_shortcut, season_start_year, team_id, d.matchday
    FROM fact_team_match CROSS JOIN generate_series(1, 34) AS d (matchday)
),
running AS (
    SELECT
        td.league_shortcut, td.season_start_year, td.matchday, td.team_id,
        COUNT(tm.match_id) OVER w AS played,
        COUNT(*) FILTER (WHERE tm.points = 3) OVER w AS won,
        COUNT(*) FILTER (WHERE tm.points = 1) OVER w AS drawn,
        COUNT(*) FILTER (WHERE tm.points = 0) OVER w AS lost,
        COALESCE(SUM(tm.goals_for) OVER w, 0) AS goals_for,
        COALESCE(SUM(tm.goals_against) OVER w, 0) AS goals_against,
        COALESCE(SUM(tm.points) OVER w, 0) AS points
    FROM team_days td
    LEFT JOIN fact_team_match tm USING (league_shortcut, season_start_year, matchday, team_id)
    WINDOW w AS (PARTITION BY td.league_shortcut, td.season_start_year, td.team_id ORDER BY td.matchday)
)
SELECT
    r.league_shortcut, r.season_start_year, r.matchday,
    ROW_NUMBER() OVER (
        PARTITION BY r.league_shortcut, r.season_start_year, r.matchday
        ORDER BY r.points DESC, r.goals_for - r.goals_against DESC, r.goals_for DESC, t.team_name
    ) AS position,
    r.team_id, t.team_name, r.played, r.won, r.drawn, r.lost,
    r.goals_for, r.goals_against, r.goals_for - r.goals_against AS goal_diff, r.points
FROM running r
JOIN dim_team t USING (team_id);

CREATE UNIQUE INDEX idx_mart_table ON mart_league_table (league_shortcut, season_start_year, matchday, position);

-- Home, draw and away shares per season and crowd situation.
-- Closed doors: no spectators recorded between the first ghost match (11 March 2020)
-- and the end of the 2020/21 season.
CREATE MATERIALIZED VIEW mart_home_advantage AS
SELECT
    league_shortcut, season_start_year,
    CASE WHEN kickoff_utc BETWEEN '2020-03-11' AND '2021-06-01' AND COALESCE(attendance, 0) = 0
         THEN 'Closed doors' ELSE 'With fans' END AS crowd,
    COUNT(*) AS matches,
    COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) AS home_wins,
    COUNT(*) FILTER (WHERE home_goals_ft = away_goals_ft) AS draws,
    COUNT(*) FILTER (WHERE home_goals_ft < away_goals_ft) AS away_wins,
    SUM(home_goals_ft) AS home_goals,
    SUM(away_goals_ft) AS away_goals,
    AVG(attendance) FILTER (WHERE attendance > 0) AS avg_attendance
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL
GROUP BY 1, 2, 3;

CREATE MATERIALIZED VIEW mart_goal_minutes AS
SELECT
    m.league_shortcut, m.season_start_year,
    CASE WHEN g.minute BETWEEN 1 AND 15 THEN '1-15'
         WHEN g.minute BETWEEN 16 AND 30 THEN '16-30'
         WHEN g.minute BETWEEN 31 AND 45 THEN '31-45+'
         WHEN g.minute BETWEEN 46 AND 60 THEN '46-60'
         WHEN g.minute BETWEEN 61 AND 75 THEN '61-75'
         WHEN g.minute > 75 THEN '76-90+' END AS minute_bucket,
    COUNT(*) AS goals
FROM fact_goal g
JOIN fact_match m USING (match_id)
WHERE g.minute >= 1
GROUP BY 1, 2, 3;

-- Real points against what the Elo model expected. Positive = lucky (or underrated).
CREATE MATERIALIZED VIEW mart_expected_points AS
SELECT
    league_shortcut, season_start_year, team_id, team_name,
    SUM(points) AS points,
    ROUND(SUM(expected_points), 1) AS expected_points,
    ROUND(SUM(points) - SUM(expected_points), 1) AS difference
FROM mart_team_match
GROUP BY 1, 2, 3, 4;

-- How good were the season simulations? Brier score per matchday and question,
-- next to a guess that gives every team the same chance.
CREATE MATERIALIZED VIEW mart_sim_accuracy AS
WITH judged AS (
    SELECT
        s.league_shortcut, s.season_start_year, s.as_of_matchday, q.question, q.probability,
        CASE q.question WHEN 'title' THEN f.position = 1
                        WHEN 'top4' THEN f.position <= 4
                        ELSE f.position >= 16 END::INT AS happened,
        CASE q.question WHEN 'title' THEN 1 WHEN 'top4' THEN 4 ELSE 3 END / 18.0 AS naive
    FROM sim_results s
    JOIN season_status c USING (league_shortcut, season_start_year)
    JOIN mart_league_table f
      ON f.league_shortcut = s.league_shortcut AND f.season_start_year = s.season_start_year
     AND f.team_id = s.team_id AND f.matchday = 34
    CROSS JOIN LATERAL (VALUES ('title', s.p_title), ('top4', s.p_top4), ('relegation', s.p_relegation))
        AS q (question, probability)
    WHERE c.is_complete
)
SELECT
    as_of_matchday, question,
    COUNT(*) AS n_teams,
    AVG(POWER(probability - happened, 2)) AS brier_score,
    AVG(POWER(naive - happened, 2)) AS naive_brier
FROM judged
GROUP BY 1, 2;

-- Goal by goal: the 15 biggest comebacks (newest first), for the replay on the home page.
CREATE MATERIALIZED VIEW mart_comeback AS
WITH turned AS (
    SELECT m.match_id, m.kickoff_utc,
           MAX(CASE WHEN m.home_goals_ft > m.away_goals_ft THEN g.score_away_after - g.score_home_after
                    ELSE g.score_home_after - g.score_away_after END) AS goals_behind
    FROM fact_match m
    JOIN fact_goal g USING (match_id)
    WHERE m.home_goals_ft <> m.away_goals_ft
    GROUP BY m.match_id
    -- only matches where every goal is known, with its minute
    HAVING COUNT(*) = m.home_goals_ft + m.away_goals_ft AND COUNT(*) = COUNT(g.minute)
       AND MAX(g.score_home_after) = m.home_goals_ft AND MAX(g.score_away_after) = m.away_goals_ft
    ORDER BY goals_behind DESC, m.kickoff_utc DESC
    LIMIT 15
)
SELECT
    t.goals_behind, m.match_id, m.league_shortcut, m.season_start_year, m.matchday, m.kickoff_utc,
    h.team_name AS home_team, a.team_name AS away_team,
    COALESCE(h.short_name, h.team_name) AS home_short, COALESCE(a.short_name, a.team_name) AS away_short,
    g.goal_no, g.minute, g.scorer_name, g.score_home_after, g.score_away_after,
    g.score_home_after > g.score_home_before AS home_scored
FROM turned t
JOIN fact_match m USING (match_id)
JOIN goal_detail g USING (match_id)
JOIN dim_team h ON h.team_id = m.home_team_id
JOIN dim_team a ON a.team_id = m.away_team_id;
