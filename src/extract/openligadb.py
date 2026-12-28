"""Downloads seasons and official tables from OpenLigaDB into data/raw."""
import json
import logging
import time

import requests

from src.config import BASE_URL, LEAGUES, MATCHDAYS, MATCHES_PER_SEASON, RAW_DIR, SEASONS

log = logging.getLogger("extract")

WAIT_BETWEEN_CALLS = 1  # seconds, OpenLigaDB is run by volunteers
RETRY_STATUS = {429, 500, 502, 503, 504}


def get_data(path, tries=3):
    """Call one endpoint and return the JSON, or None if it keeps failing."""
    for attempt in range(1, tries + 1):
        try:
            response = requests.get(f"{BASE_URL}/{path}", timeout=60)
            if response.status_code not in RETRY_STATUS:
                response.raise_for_status()
                return response.json()
            error = f"HTTP {response.status_code}"
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            error = exc
        except (requests.exceptions.RequestException, ValueError) as exc:
            log.error("Failed: %s -> %s", path, exc)
            return None
        finally:
            time.sleep(WAIT_BETWEEN_CALLS)
        log.warning("Try %s/%s for %s: %s", attempt, tries, path, error)
        time.sleep(5 * attempt)
    log.error("Gave up on %s", path)
    return None


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    """Write through a temp file, so a cancelled run never leaves half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def season_file(league, season):
    return RAW_DIR / f"{league}_{season}.json"


def table_file(league, season):
    return RAW_DIR / f"table_{league}_{season}.json"


def is_complete(matches):
    """306 matches and all of them finished."""
    return len(matches) == MATCHES_PER_SEASON and all(m.get("matchIsFinished") for m in matches)


def extract_full(refresh=False, offline=False):
    """Fetch every league-season that is not in data/raw yet.

    refresh=True downloads everything again, offline=True never calls the API.
    Returns the list of files that could not be downloaded.
    """
    missing, failed_in_a_row = [], 0
    for league in LEAGUES:
        for season in SEASONS:
            jobs = [
                (season_file(league, season), f"getmatchdata/{league}/{season}"),
                (table_file(league, season), f"getbltable/{league}/{season}"),
            ]
            for target, path in jobs:
                if target.exists() and not refresh:
                    continue
                data = None if offline else get_data(path)
                if data:
                    write_json(target, data)
                    log.info("%s: %s rows", target.name, len(data))
                    failed_in_a_row = 0
                else:
                    missing.append(target.name)
                    failed_in_a_row += 1
                    if failed_in_a_row == 3 and not offline:
                        raise ConnectionError("OpenLigaDB does not answer. Files saved so far are kept, run the same command again later.")
    return missing


def extract_incremental():
    """Update only seasons that are still running.

    A matchday is fetched again when it has unfinished matches or when the API
    says it changed since the last run. Finished seasons are skipped.
    Returns (changed league-seasons, files that could not be downloaded).
    """
    state_file = RAW_DIR / "last_change.json"
    state = read_json(state_file) if state_file.exists() else {}
    changed, missing = set(), []

    for league in LEAGUES:
        for season in SEASONS:
            target = season_file(league, season)
            if not target.exists():
                data = get_data(f"getmatchdata/{league}/{season}")
                if not data:
                    missing.append(target.name)
                    continue
                write_json(target, data)
                changed.add((league, season))
            elif not is_complete(read_json(target)):
                if _update_matchdays(league, season, target, state):
                    changed.add((league, season))

            if (league, season) in changed or not table_file(league, season).exists():
                table = get_data(f"getbltable/{league}/{season}")
                if table:
                    write_json(table_file(league, season), table)
                else:
                    missing.append(table_file(league, season).name)

    write_json(state_file, state)
    return changed, missing


def _update_matchdays(league, season, target, state):
    """Refresh the open or edited matchdays of one season file. True if anything changed."""
    matches = {m["matchID"]: m for m in read_json(target)}
    before = json.dumps(matches, sort_keys=True)

    for matchday in range(1, MATCHDAYS + 1):
        current = [m for m in matches.values() if (m.get("group") or {}).get("groupOrderID") == matchday]
        finished = bool(current) and all(m.get("matchIsFinished") for m in current)
        key = f"{league}_{season}_{matchday}"
        last_change = get_data(f"getlastchangedate/{league}/{season}/{matchday}")
        if finished and last_change and state.get(key) == last_change:
            continue
        fresh = get_data(f"getmatchdata/{league}/{season}/{matchday}")
        if fresh:
            for match in current:  # drop fixtures that were deleted or moved
                matches.pop(match["matchID"], None)
            matches.update({m["matchID"]: m for m in fresh})
            state[key] = last_change

    if json.dumps(matches, sort_keys=True) == before:
        return False
    write_json(target, list(matches.values()))
    return True
