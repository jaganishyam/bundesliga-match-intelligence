"""The API is replaced by a fake here, no internet needed."""
import pytest
import requests

from src.extract import openligadb as api
from tests.conftest import api_match


class FakeResponse:
    def __init__(self, status, data=None):
        self.status_code, self._data = status, data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def test_temporary_errors_are_retried(monkeypatch):
    answers = [FakeResponse(503), FakeResponse(200, [1, 2])]
    monkeypatch.setattr(api.requests, "get", lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(api.time, "sleep", lambda s: None)
    assert api.get_data("getmatchdata/bl1/2024") == [1, 2]


def test_unknown_page_returns_none(monkeypatch):
    monkeypatch.setattr(api.requests, "get", lambda *a, **k: FakeResponse(404))
    monkeypatch.setattr(api.time, "sleep", lambda s: None)
    assert api.get_data("getmatchdata/bl1/1900") is None


def _setup(monkeypatch, tmp_path, answers):
    calls = []

    def fake_get(path):
        calls.append(path)
        return answers.get(path)

    monkeypatch.setattr(api, "RAW_DIR", tmp_path)
    monkeypatch.setattr(api, "LEAGUES", {"bl1": 1})
    monkeypatch.setattr(api, "SEASONS", [2024])
    monkeypatch.setattr(api, "MATCHDAYS", 2)
    monkeypatch.setattr(api, "MATCHES_PER_SEASON", 2)
    monkeypatch.setattr(api, "get_data", fake_get)
    return calls


def test_full_mode_uses_the_raw_files(monkeypatch, tmp_path):
    answers = {"getmatchdata/bl1/2024": [api_match(1)], "getbltable/bl1/2024": [{"teamInfoId": 1, "points": 3}]}
    calls = _setup(monkeypatch, tmp_path, answers)
    assert api.extract_full() == []
    api.extract_full()
    assert len(calls) == 2  # second run reads the files, no new calls


def test_download_stops_when_the_api_is_down(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, {})
    monkeypatch.setattr(api, "SEASONS", range(2010, 2026))
    with pytest.raises(ConnectionError, match="does not answer"):
        api.extract_full()
    assert len(calls) == 3


def test_incremental_fetches_only_what_changed(monkeypatch, tmp_path):
    done, still_open = api_match(1, day=1), api_match(2, day=2, home=2, away=1, final=None)
    answers = {
        "getmatchdata/bl1/2024/2": [api_match(2, day=2, home=2, away=1, final=(1, 1))],
        "getlastchangedate/bl1/2024/1": "2024-08-01T18:00:00",
        "getlastchangedate/bl1/2024/2": "2024-08-02T18:00:00",
        "getbltable/bl1/2024": [{"teamInfoId": 1, "points": 4}],
    }
    calls = _setup(monkeypatch, tmp_path, answers)
    api.write_json(tmp_path / "bl1_2024.json", [done, still_open])
    api.write_json(tmp_path / "last_change.json", {"bl1_2024_1": "2024-08-01T18:00:00"})

    changed, missing = api.extract_incremental()
    assert changed == {("bl1", 2024)} and missing == []
    assert "getmatchdata/bl1/2024/1" not in calls and "getmatchdata/bl1/2024/2" in calls

    calls.clear()  # the season is complete now, so nothing is fetched any more
    assert api.extract_incremental() == (set(), [])
    assert calls == []
