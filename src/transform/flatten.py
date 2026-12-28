"""Turns the nested OpenLigaDB JSON into flat tables.

What I learned from looking at the raw matches first:
- matchResults is a list. resultTypeID 2 is the final score ("Endergebnis"),
  resultTypeID 1 is halftime ("Halbzeit"). The order in the list is not a rule.
- In bl2 2010/11 every resultTypeID is 0. There only the name tells which score it is.
- Three clubs have two team ids. config/team_aliases.csv maps the second one back.
- lastUpdateDateTime is German local time without a timezone.
- location can be null, or an object with empty strings.
- goals can miss the minute, the scorer or even the score.
"""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from src.config import CONFIG_DIR, LEAGUES, MATCHDAYS

BERLIN = ZoneInfo("Europe/Berlin")
FINAL, HALFTIME = 2, 1
MAX_ATTENDANCE = 90_000  # the biggest stadium holds 81,365
RESULT_NAMES = {FINAL: "Endergebnis", HALFTIME: "Halbzeit"}  # also "Halbzeitergebnis"

ALIASES = pd.read_csv(CONFIG_DIR / "team_aliases.csv").set_index("team_id")["main_team_id"].to_dict()

MATCH_COLUMNS = [
    "match_id", "league_shortcut", "season_start_year", "matchday", "kickoff_utc",
    "home_team_id", "away_team_id", "home_goals_ht", "away_goals_ht", "home_goals_ft",
    "away_goals_ft", "is_finished", "attendance", "venue_id", "last_update_utc",
]
GOAL_COLUMNS = [
    "goal_id", "match_id", "minute", "scorer_id", "scorer_name", "score_home_after",
    "score_away_after", "is_penalty", "is_own_goal", "is_overtime",
]
REJECT_COLUMNS = ["record_type", "record_id", "league_shortcut", "season_start_year", "reason"]


def clean_text(value, max_length=None):
    """Trim, collapse spaces and turn empty strings into None. Longer text than the column allows is cut."""
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value[:max_length] or None


def clean_scorer(name):
    """'  Gomez, Mario ' becomes 'Mario Gomez'."""
    name = clean_text(name, 100)
    if name and name.count(",") == 1:
        last, first = [part.strip() for part in name.split(",")]
        name = f"{first} {last}".strip()
    return name


def to_utc(value, local=False):
    """Parse an API timestamp. local=True means it is German time without an offset."""
    if not value:
        return None
    # The API trims fractions of a second ("10.6", "10.647"), which older Python versions cannot read.
    parsed = datetime.fromisoformat(re.sub(r"\.\d+", "", value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=BERLIN if local else timezone.utc)
    return parsed.astimezone(timezone.utc)


def get_score(match, type_id):
    """(home, away) for one result type, or (None, None) when it was not entered."""
    for result in match.get("matchResults") or []:
        found = result.get("resultTypeID")
        if not found and (result.get("resultName") or "").startswith(RESULT_NAMES[type_id]):
            found = type_id
        if found == type_id:
            home, away = result.get("pointsTeam1"), result.get("pointsTeam2")
            if home is not None and away is not None and home >= 0 and away >= 0:
                return home, away
    return None, None


def get_team_id(team):
    """Team id, with second ids mapped to the main one."""
    team_id = (team or {}).get("teamId")
    return ALIASES.get(team_id, team_id)


def get_matchday(match):
    """'12. Spieltag' gives 12. Falls back to groupOrderID."""
    group = match.get("group") or {}
    found = re.match(r"\s*(\d+)\.\s*Spieltag", group.get("groupName") or "")
    return int(found.group(1)) if found else group.get("groupOrderID")


def flatten_match(match, league, season):
    """One API match object as one fact_match row."""
    home_ft, away_ft = get_score(match, FINAL)
    home_ht, away_ht = get_score(match, HALFTIME)
    viewers = match.get("numberOfViewers")
    return {
        "match_id": match["matchID"],
        "league_shortcut": league,
        "season_start_year": season,
        "matchday": get_matchday(match),
        "kickoff_utc": to_utc(match.get("matchDateTimeUTC")) or to_utc(match.get("matchDateTime"), local=True),
        "home_team_id": get_team_id(match.get("team1")),
        "away_team_id": get_team_id(match.get("team2")),
        "home_goals_ht": home_ht,
        "away_goals_ht": away_ht,
        "home_goals_ft": home_ft,
        "away_goals_ft": away_ft,
        "is_finished": bool(match.get("matchIsFinished")),
        "attendance": viewers if viewers is not None and viewers >= 0 else None,
        "venue_id": (match.get("location") or {}).get("locationID") or None,
        "last_update_utc": to_utc(match.get("lastUpdateDateTime"), local=True),
    }


def flatten_goals(match):
    """All goals of one match as fact_goal rows."""
    return [
        {
            "goal_id": goal["goalID"],
            "match_id": match["matchID"],
            "minute": goal.get("matchMinute"),
            "scorer_id": goal.get("goalGetterID") or None,
            "scorer_name": clean_scorer(goal.get("goalGetterName")),
            "score_home_after": goal.get("scoreTeam1"),
            "score_away_after": goal.get("scoreTeam2"),
            "is_penalty": bool(goal.get("isPenalty")),
            "is_own_goal": bool(goal.get("isOwnGoal")),
            "is_overtime": bool(goal.get("isOvertime")),
        }
        for goal in match.get("goals") or []
    ]


def split_rejects(matches):
    """Separate rows the database could not accept. They are logged, not lost."""
    rejects = []

    def take_out(df, bad, reason):
        for row in df[bad].itertuples():
            rejects.append(("match", row.match_id, row.league_shortcut, row.season_start_year, reason))
        return df[~bad]

    needed = ["kickoff_utc", "home_team_id", "away_team_id", "matchday"]
    matches = take_out(matches, matches[needed].isna().any(axis=1), "kickoff, team or matchday missing")
    matches = take_out(matches, ~matches["matchday"].between(1, MATCHDAYS), "not a league matchday (playoff)")
    matches = take_out(matches, matches["home_team_id"] == matches["away_team_id"], "home and away team are the same")

    # If volunteers entered a fixture twice keep the finished, most recently edited one.
    matches = matches.sort_values(["is_finished", "last_update_utc"], ascending=False, na_position="last")
    matches = take_out(matches, matches.duplicated("match_id"), "match id twice in the raw files")
    fixture = ["league_shortcut", "season_start_year", "home_team_id", "away_team_id"]
    matches = take_out(matches, matches.duplicated(fixture), "fixture entered twice")
    return matches, rejects


def repair_kickoffs(matches):
    """A kickoff outside the season is a typing error (wrong year). Use the usual time of that matchday.

    One wrong year would put the match at the end of the rating history, so it is
    repaired here and reported together with the rejected rows.
    """
    year = matches["season_start_year"]
    first = pd.to_datetime(year.astype(str) + "-07-01", utc=True)
    last = pd.to_datetime((year + 1).astype(str) + "-07-15", utc=True)
    wrong = (matches["kickoff_utc"] < first) | (matches["kickoff_utc"] >= last)
    if not wrong.any():
        return matches, []
    matches = matches.copy()
    day = ["league_shortcut", "season_start_year", "matchday"]
    usual = matches["kickoff_utc"].mask(wrong).groupby([matches[c] for c in day]).transform("median")
    fixable = wrong & usual.notna()
    matches.loc[fixable, "kickoff_utc"] = usual[fixable]
    notes = [("repair", m.match_id, m.league_shortcut, m.season_start_year, "kickoff outside the season, set to the median of the matchday")
             for m in matches[fixable].itertuples()]
    return matches, notes


def _latest(rows, key):
    """One row per key: the newest non-empty value of every column."""
    return rows.sort_values("season").groupby(key, as_index=False).last().drop(columns="season")


def flatten_seasons(seasons):
    """seasons maps (league, season) to the raw match list. Returns all clean tables."""
    matches, goals, teams, venues, leagues = [], [], [], [], []
    for (league, season), raw in seasons.items():
        for match in raw:
            matches.append(flatten_match(match, league, season))
            goals.extend(flatten_goals(match))
            for side in ("team1", "team2"):
                team = match.get(side) or {}
                if team.get("teamId"):
                    icon = clean_text(team.get("teamIconUrl"))
                    teams.append((get_team_id(team), clean_text(team.get("teamName"), 100) or f"Team {team['teamId']}",
                                  clean_text(team.get("shortName"), 50),
                                  icon if icon and len(icon) <= 300 else None, season))  # half a URL is no use
            place = match.get("location") or {}
            if place.get("locationID"):
                venues.append((place["locationID"], clean_text(place.get("locationCity"), 100),
                               clean_text(place.get("locationStadium"), 150), season))
        if raw:
            # "1. Fußball-Bundesliga 2024/2025" -> without the season
            name = re.sub(r"\s*\d{4}\s*/\s*\d{2,4}\s*$", "", clean_text(raw[0].get("leagueName")) or league)
            leagues.append((league, name, LEAGUES[league], season))

    matches = pd.DataFrame(matches, columns=MATCH_COLUMNS)
    matches, rejects = split_rejects(matches)

    goals = pd.DataFrame(goals, columns=GOAL_COLUMNS)
    goals = goals[goals["match_id"].isin(matches["match_id"])].drop_duplicates("goal_id", keep="last")
    after = goals[["score_home_after", "score_away_after"]].apply(pd.to_numeric)
    no_score = after.isna().any(axis=1) | (after < 0).any(axis=1) | (after > 20).any(axis=1)
    rejects += [("goal", goal_id, None, None, "score after the goal is missing or impossible") for goal_id in goals.loc[no_score, "goal_id"]]
    goals = goals[~no_score]

    whole_numbers = {
        "matches": ["matchday", "home_team_id", "away_team_id", "home_goals_ht", "away_goals_ht",
                    "home_goals_ft", "away_goals_ft", "attendance", "venue_id"],
        "goals": ["minute", "scorer_id", "score_home_after", "score_away_after"],
    }
    matches = matches.astype({c: "Int64" for c in whole_numbers["matches"]})
    goals = goals.astype({c: "Int64" for c in whole_numbers["goals"]})
    for column in ("kickoff_utc", "last_update_utc"):
        matches[column] = pd.to_datetime(matches[column], utc=True)
    matches, repairs = repair_kickoffs(matches)
    rejects += repairs
    too_many = (matches["attendance"] > MAX_ATTENDANCE).fillna(False).astype(bool)
    rejects += [("repair", m.match_id, m.league_shortcut, m.season_start_year, f"attendance of {m.attendance} is impossible, removed")
                for m in matches[too_many].itertuples()]
    matches.loc[too_many, "attendance"] = pd.NA

    return {
        "dim_league": _latest(pd.DataFrame(leagues, columns=["league_shortcut", "league_name", "tier", "season"]), "league_shortcut"),
        "dim_team": _latest(pd.DataFrame(teams, columns=["team_id", "team_name", "short_name", "icon_url", "season"]), "team_id"),
        "dim_venue": _latest(pd.DataFrame(venues, columns=["venue_id", "city", "stadium", "season"]), "venue_id"),
        "fact_match": matches.sort_values(["kickoff_utc", "match_id"]).reset_index(drop=True),
        "fact_goal": goals.reset_index(drop=True),
        "etl_reject": pd.DataFrame(rejects, columns=REJECT_COLUMNS),
    }


def flatten_table(raw, league, season):
    """Official points per team from getbltable."""
    return pd.DataFrame(
        [(league, season, ALIASES.get(row["teamInfoId"], row["teamInfoId"]), row["points"]) for row in raw],
        columns=["league_shortcut", "season_start_year", "team_id", "official_points"],
    )
