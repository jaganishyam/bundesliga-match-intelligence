-- Indexes on the columns the app and the queries join and filter on.
-- Primary keys and the fixture UNIQUE constraint already have their own.

CREATE INDEX IF NOT EXISTS idx_match_season_day ON fact_match (league_shortcut, season_start_year, matchday);
CREATE INDEX IF NOT EXISTS idx_match_home ON fact_match (home_team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_match_away ON fact_match (away_team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_match_kickoff ON fact_match (kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_match_venue ON fact_match (venue_id);
CREATE INDEX IF NOT EXISTS idx_goal_match ON fact_goal (match_id);
CREATE INDEX IF NOT EXISTS idx_elo_match ON elo_rating (match_id);
CREATE INDEX IF NOT EXISTS idx_dq_run ON dq_results (run_id);
