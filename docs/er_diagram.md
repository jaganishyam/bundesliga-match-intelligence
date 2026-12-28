# ER diagram

```mermaid
erDiagram
    dim_league ||--o{ fact_match : "is played in"
    dim_team ||--o{ fact_match : "home team"
    dim_team ||--o{ fact_match : "away team"
    dim_venue |o--o{ fact_match : "hosts"
    fact_match ||--o{ fact_goal : "has"
    fact_match ||--o{ elo_rating : "changes"
    dim_team ||--o{ elo_rating : "has"
    fact_match ||--o{ match_prediction : "is predicted by"
    dim_league ||--o{ sim_results : "is simulated"
    dim_team ||--o{ sim_results : "has chances"
    dim_league ||--o{ table_validation : "is checked"
    dim_team ||--o{ table_validation : "is checked"
    dim_team ||--o{ validation_exception : "is explained"
    etl_run_log ||--o{ dq_results : "produces"

    dim_league {
        varchar league_shortcut PK
        varchar league_name
        smallint tier
    }
    dim_team {
        int team_id PK
        varchar team_name
        varchar short_name
        varchar icon_url
    }
    dim_venue {
        int venue_id PK
        varchar city
        varchar stadium
    }
    fact_match {
        int match_id PK
        varchar league_shortcut FK
        smallint season_start_year
        smallint matchday
        timestamptz kickoff_utc
        int home_team_id FK
        int away_team_id FK
        smallint home_goals_ht
        smallint away_goals_ht
        smallint home_goals_ft
        smallint away_goals_ft
        boolean is_finished
        int attendance
        int venue_id FK
        timestamptz last_update_utc
    }
    fact_goal {
        int goal_id PK
        int match_id FK
        smallint minute
        int scorer_id
        varchar scorer_name
        smallint score_home_after
        smallint score_away_after
        boolean is_penalty
        boolean is_own_goal
        boolean is_overtime
    }
    elo_rating {
        int team_id PK, FK
        int match_id PK, FK
        numeric rating_before
        numeric rating_after
        numeric k_factor
    }
    match_prediction {
        int match_id PK, FK
        varchar model_name PK
        varchar dataset
        numeric p_home
        numeric p_draw
        numeric p_away
    }
    sim_results {
        varchar league_shortcut PK, FK
        smallint season_start_year PK
        smallint as_of_matchday PK
        int team_id PK, FK
        numeric expected_points
        numeric p_title
        numeric p_top4
        numeric p_relegation
        int n_sims
        timestamptz run_at
    }
    table_validation {
        varchar league_shortcut PK, FK
        smallint season_start_year PK
        int team_id PK, FK
        int official_points
        int computed_points
        int points_diff
    }
    validation_exception {
        varchar league_shortcut PK
        smallint season_start_year PK
        int team_id PK, FK
        varchar exception_type PK
        int points
        text reason
        boolean is_documented
    }
    etl_run_log {
        bigint run_id PK
        varchar pipeline_step
        timestamptz started_at
        timestamptz finished_at
        varchar status
        int rows_extracted
        int rows_loaded
        text watermark
        text error_message
    }
    dq_results {
        bigint check_id PK
        bigint run_id FK
        varchar rule_name
        varchar table_name
        varchar severity
        boolean passed
        int failed_rows
        timestamptz checked_at
    }
```

Tables without a foreign key are left out of the picture: `model_param`, `model_metric`, `model_calibration`, `analysis_result`, `index_benchmark`, `etl_reject` and `app_meta`. They are in the [data dictionary](data_dictionary.md).

The app reads materialized views that are built from these tables (`sql/04_marts.sql`).
