-- Bundesliga Match Intelligence: tables.
-- Safe to run again: nothing is dropped here except plain views.

-- Shared pipeline tables ----------------------------------------------------

CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_step  VARCHAR(100) NOT NULL,
    started_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at    TIMESTAMPTZ,
    status         VARCHAR(20) NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED')),
    rows_extracted INT,
    rows_loaded    INT,
    watermark      TEXT,
    error_message  TEXT
);

CREATE TABLE IF NOT EXISTS dq_results (
    check_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      BIGINT REFERENCES etl_run_log (run_id),
    rule_name   VARCHAR(150) NOT NULL,
    table_name  VARCHAR(100) NOT NULL,
    severity    VARCHAR(10) NOT NULL CHECK (severity IN ('ERROR', 'WARN')),
    passed      BOOLEAN NOT NULL,
    failed_rows INT NOT NULL DEFAULT 0,
    checked_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Rows the pipeline refused to load or had to repair, with the reason.
CREATE TABLE IF NOT EXISTS etl_reject (
    record_type       VARCHAR(20) NOT NULL,
    record_id         BIGINT NOT NULL,
    league_shortcut   VARCHAR(10),
    season_start_year SMALLINT,
    reason            VARCHAR(200) NOT NULL,
    PRIMARY KEY (record_type, record_id, reason)
);

CREATE TABLE IF NOT EXISTS app_meta (
    meta_key   VARCHAR(50) PRIMARY KEY,
    meta_value TEXT
);

-- Dimensions ----------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dim_league (
    league_shortcut VARCHAR(10) PRIMARY KEY,
    league_name     VARCHAR(100) NOT NULL,
    tier            SMALLINT NOT NULL CHECK (tier IN (1, 2))
);

CREATE TABLE IF NOT EXISTS dim_team (
    team_id    INT PRIMARY KEY,
    team_name  VARCHAR(100) NOT NULL,
    short_name VARCHAR(50),
    icon_url   VARCHAR(300)
);

CREATE TABLE IF NOT EXISTS dim_venue (
    venue_id INT PRIMARY KEY,
    city     VARCHAR(100),
    stadium  VARCHAR(150)
);

-- Facts ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS fact_match (
    match_id          INT PRIMARY KEY,
    league_shortcut   VARCHAR(10) NOT NULL REFERENCES dim_league,
    season_start_year SMALLINT NOT NULL,
    matchday          SMALLINT NOT NULL CHECK (matchday BETWEEN 1 AND 34),
    kickoff_utc       TIMESTAMPTZ NOT NULL,
    home_team_id      INT NOT NULL REFERENCES dim_team,
    away_team_id      INT NOT NULL REFERENCES dim_team,
    home_goals_ht     SMALLINT CHECK (home_goals_ht >= 0),
    away_goals_ht     SMALLINT CHECK (away_goals_ht >= 0),
    home_goals_ft     SMALLINT CHECK (home_goals_ft >= 0),
    away_goals_ft     SMALLINT CHECK (away_goals_ft >= 0),
    is_finished       BOOLEAN NOT NULL,
    attendance        INT CHECK (attendance >= 0),
    venue_id          INT REFERENCES dim_venue,
    last_update_utc   TIMESTAMPTZ,
    CONSTRAINT different_teams CHECK (home_team_id <> away_team_id),
    CONSTRAINT one_fixture_per_season
        UNIQUE (league_shortcut, season_start_year, home_team_id, away_team_id)
);

CREATE TABLE IF NOT EXISTS fact_goal (
    goal_id          INT PRIMARY KEY,
    match_id         INT NOT NULL REFERENCES fact_match ON DELETE CASCADE,
    minute           SMALLINT,
    scorer_id        INT,
    scorer_name      VARCHAR(100),
    score_home_after SMALLINT NOT NULL,
    score_away_after SMALLINT NOT NULL,
    is_penalty       BOOLEAN NOT NULL,
    is_own_goal      BOOLEAN NOT NULL,
    is_overtime      BOOLEAN NOT NULL
);

-- Validation ----------------------------------------------------------------

CREATE TABLE IF NOT EXISTS table_validation (
    league_shortcut   VARCHAR(10) REFERENCES dim_league,
    season_start_year SMALLINT,
    team_id           INT REFERENCES dim_team,
    official_points   INT NOT NULL,
    computed_points   INT NOT NULL,
    points_diff       INT NOT NULL,
    PRIMARY KEY (league_shortcut, season_start_year, team_id)
);

-- Why a team-season is off. is_documented = the reason is known and checked.
CREATE TABLE IF NOT EXISTS validation_exception (
    league_shortcut   VARCHAR(10),
    season_start_year SMALLINT,
    team_id           INT REFERENCES dim_team,
    exception_type    VARCHAR(40) NOT NULL,
    points            INT NOT NULL,
    reason            TEXT NOT NULL,
    is_documented     BOOLEAN NOT NULL,
    PRIMARY KEY (league_shortcut, season_start_year, team_id, exception_type)
);

-- Model ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS model_param (
    param_name  VARCHAR(50) PRIMARY KEY,
    param_value DOUBLE PRECISION NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS elo_rating (
    team_id       INT REFERENCES dim_team,
    match_id      INT REFERENCES fact_match ON DELETE CASCADE,
    rating_before NUMERIC(7, 2) NOT NULL,
    rating_after  NUMERIC(7, 2) NOT NULL,
    k_factor      NUMERIC(6, 2) NOT NULL,
    PRIMARY KEY (team_id, match_id)
);

CREATE TABLE IF NOT EXISTS match_prediction (
    match_id   INT REFERENCES fact_match ON DELETE CASCADE,
    model_name VARCHAR(20) CHECK (model_name IN ('elo', 'poisson', 'baseline')),
    dataset    VARCHAR(10) NOT NULL CHECK (dataset IN ('train', 'test')),
    p_home     NUMERIC(6, 5) NOT NULL,
    p_draw     NUMERIC(6, 5) NOT NULL,
    p_away     NUMERIC(6, 5) NOT NULL,
    PRIMARY KEY (match_id, model_name)
);

-- league_shortcut 'all' and season_start_year 0 hold the totals.
CREATE TABLE IF NOT EXISTS model_metric (
    model_name        VARCHAR(20),
    league_shortcut   VARCHAR(10),
    season_start_year SMALLINT,
    n_matches         INT NOT NULL,
    brier_score       NUMERIC(7, 5) NOT NULL,
    log_loss          NUMERIC(7, 5) NOT NULL,
    PRIMARY KEY (model_name, league_shortcut, season_start_year)
);

CREATE TABLE IF NOT EXISTS model_calibration (
    model_name     VARCHAR(20),
    outcome        VARCHAR(10) CHECK (outcome IN ('home', 'draw', 'away', 'all')),
    bucket         SMALLINT CHECK (bucket BETWEEN 0 AND 9),
    n_predictions  INT NOT NULL,
    mean_predicted NUMERIC(6, 5) NOT NULL,
    observed_share NUMERIC(6, 5) NOT NULL,
    PRIMARY KEY (model_name, outcome, bucket)
);

CREATE TABLE IF NOT EXISTS sim_results (
    league_shortcut   VARCHAR(10) REFERENCES dim_league,
    season_start_year SMALLINT,
    as_of_matchday    SMALLINT CHECK (as_of_matchday BETWEEN 0 AND 34),
    team_id           INT REFERENCES dim_team,
    expected_points   NUMERIC(5, 1) NOT NULL,
    p_title           NUMERIC(5, 4) NOT NULL,
    p_top4            NUMERIC(5, 4) NOT NULL,
    p_relegation      NUMERIC(5, 4) NOT NULL,
    n_sims            INT NOT NULL,
    run_at            TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (league_shortcut, season_start_year, as_of_matchday, team_id)
);

-- Answers to the queries in 03_analysis_queries.sql, saved for the app.
CREATE TABLE IF NOT EXISTS analysis_result (
    query_no    VARCHAR(5) PRIMARY KEY,
    title       TEXT NOT NULL,
    note        TEXT,
    sql_text    TEXT NOT NULL,
    result_json TEXT NOT NULL,
    runtime_ms  NUMERIC(10, 1) NOT NULL,
    refreshed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS index_benchmark (
    step_no     SMALLINT PRIMARY KEY,
    setup       TEXT NOT NULL,
    median_ms   NUMERIC(10, 3) NOT NULL,
    plan_text   TEXT NOT NULL,
    measured_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Views ---------------------------------------------------------------------

-- Two rows per match, one from each team's side.
CREATE OR REPLACE VIEW fact_team_match AS
SELECT
    match_id, league_shortcut, season_start_year, matchday, kickoff_utc,
    home_team_id AS team_id,
    away_team_id AS opponent_id,
    TRUE AS is_home,
    home_goals_ft AS goals_for,
    away_goals_ft AS goals_against,
    CASE WHEN home_goals_ft > away_goals_ft THEN 3 WHEN home_goals_ft = away_goals_ft THEN 1 ELSE 0 END AS points
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL
UNION ALL
SELECT
    match_id, league_shortcut, season_start_year, matchday, kickoff_utc,
    away_team_id, home_team_id, FALSE, away_goals_ft, home_goals_ft,
    CASE WHEN away_goals_ft > home_goals_ft THEN 3 WHEN away_goals_ft = home_goals_ft THEN 1 ELSE 0 END
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL;

-- Goals with the score before the goal. scorer_key merges spellings such as
-- "Thomas Müller" and "T. Müller": first letter plus the rest of the name.
CREATE OR REPLACE VIEW goal_detail AS
SELECT
    g.*,
    LAG(score_home_after, 1, 0::SMALLINT) OVER in_match AS score_home_before,
    LAG(score_away_after, 1, 0::SMALLINT) OVER in_match AS score_away_before,
    ROW_NUMBER() OVER in_match AS goal_no,
    LOWER(CASE WHEN POSITION(' ' IN scorer_name) > 0
               THEN LEFT(scorer_name, 1) || '. ' || SUBSTRING(scorer_name FROM POSITION(' ' IN scorer_name) + 1)
               ELSE scorer_name END) AS scorer_key
FROM fact_goal g
WINDOW in_match AS (PARTITION BY match_id ORDER BY score_home_after + score_away_after, minute, goal_id);

-- A season counts as complete only with 306 matches, all finished with a score.
CREATE OR REPLACE VIEW season_status AS
SELECT
    league_shortcut,
    season_start_year,
    COUNT(*) AS matches,
    COUNT(*) FILTER (WHERE is_finished) AS finished,
    COUNT(*) FILTER (WHERE is_finished AND home_goals_ft IS NULL) AS missing_scores,
    COUNT(*) = 306 AND BOOL_AND(is_finished AND home_goals_ft IS NOT NULL) AS is_complete
FROM fact_match
GROUP BY league_shortcut, season_start_year;
