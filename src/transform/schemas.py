"""Pandera schemas: the last look at the data before it goes to PostgreSQL."""
import pandera.pandas as pa

from src.config import FIRST_SEASON, LAST_SEASON, LEAGUES

GOALS = pa.Check.in_range(0, 20)

match_schema = pa.DataFrameSchema(
    {
        "match_id": pa.Column(int, unique=True),
        "league_shortcut": pa.Column(checks=pa.Check.isin(list(LEAGUES))),
        "season_start_year": pa.Column(int, pa.Check.in_range(FIRST_SEASON, LAST_SEASON)),
        "matchday": pa.Column("Int64", pa.Check.in_range(1, 34)),
        "home_team_id": pa.Column("Int64"),
        "away_team_id": pa.Column("Int64"),
        "home_goals_ft": pa.Column("Int64", GOALS, nullable=True),
        "away_goals_ft": pa.Column("Int64", GOALS, nullable=True),
        "attendance": pa.Column("Int64", pa.Check.ge(0), nullable=True),
        "is_finished": pa.Column(bool),
    },
    checks=pa.Check(lambda df: df["home_team_id"] != df["away_team_id"], error="team plays itself"),
)

goal_schema = pa.DataFrameSchema(
    {
        "goal_id": pa.Column(int, unique=True),
        "match_id": pa.Column(int),
        "minute": pa.Column("Int64", nullable=True),
        "score_home_after": pa.Column("Int64", GOALS),
        "score_away_after": pa.Column("Int64", GOALS),
    }
)


def validate(tables):
    """Raise a readable error listing every broken row, not just the first."""
    match_schema.validate(tables["fact_match"], lazy=True)
    if len(tables["fact_goal"]):
        goal_schema.validate(tables["fact_goal"], lazy=True)
    return tables
