# Copyright (c) 2026 Stefan Koelle (https://stefankoelle.de)
# Licensed under the MIT License. See LICENSE file in project root for details.
import json
from datetime import date
from pathlib import Path

import fetch_termine as ft
import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load(*parts):
    return json.loads(FIXTURES.joinpath(*parts).read_text(encoding="utf-8"))


def data(*parts):
    return load(*parts).get("results") or []


def ranges(name):
    return load("ranges.json")[name]


def test_snapshot_selects_today_and_excludes_finished_and_women():
    today = date(2026, 12, 17)
    fixtures = ft.normalize_fixtures(data("bzzoiro", "2026-12-17.json"), today)
    fixtures = ft.select_fixtures(fixtures, ranges("wm_2026"), today)
    fixtures = ft.enrich_fixtures(fixtures, ranges("wm_2026"))

    assert len(fixtures) == 2
    assert all(f["date"] == "2026-12-17" for f in fixtures)
    assert all(f["time_tbd"] is False for f in fixtures)
    assert {f["start"] for f in fixtures} == {"21:15", "23:15"}
    assert {f["round_label"] for f in fixtures} == {"Letzte 128"}
    assert {f["players"][0] for f in fixtures} == {"Gerwyn Price", "Ricky Evans"}
    assert all(f["url"].endswith("dart-wm-teilnehmer.php") for f in fixtures)
    assert not [f for f in fixtures if f["players"] == ["Mensur Suljović", "Stef Kosters"]]
    assert not [f for f in fixtures if "Women" in f["competition"]]


def test_tomorrow_fallback_when_today_only_finished():
    today = date(2026, 12, 17)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "tomorrow_fallback.json"), today
    )
    fixtures = ft.select_fixtures(fixtures, ranges("wm_2026"), today)

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["date"] == "2026-12-18"
    assert fixture["start"] == "13:45"
    assert fixture["round_label"] == "Letzte 128"
    assert fixture["players"] == ["Luke Littler", "Adam Sevada"]


def test_women_competitions_are_excluded():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(data("scenarios", "women.json"), today)
    fixtures = ft.select_fixtures(fixtures, ranges("grand_slam_2026"), today)
    fixtures = ft.enrich_fixtures(fixtures, ranges("grand_slam_2026"))

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["competition"] == "Grand Slam of Darts 2026, Group A"
    assert fixture["round_label"] == "Letzte 32"
    assert fixture["url"].endswith("grand-slam-of-darts.php")


def test_utc_start_is_converted_across_day_boundary():
    today = date(2026, 12, 17)
    fixtures = ft.normalize_fixtures(data("scenarios", "timezone.json"), today)

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["date"] == "2026-12-18"
    assert fixture["start"] == "00:30"
    assert fixture["time_tbd"] is False


def test_invalid_players_are_skipped():
    today = date(2026, 12, 17)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "invalid_players.json"), today
    )

    assert len(fixtures) == 1
    assert fixtures[0]["players"] == ["Gerwyn Price", "Luke Humphries"]


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Round of 128", "last_128"),
        ("Round of 64", "last_64"),
        ("Round of 32", "last_32"),
        ("Round of 16", "last_16"),
        ("Quarter-final", "quarter_final"),
        ("Quarterfinals", "quarter_final"),
        ("Semi-final", "semi_final"),
        ("Semifinals", "semi_final"),
        ("Final", "final"),
    ],
)
def test_round_names_are_mapped(name, code):
    assert ft._round_code(name) == code


def test_missing_round_is_inferred_from_same_day():
    today = date(2026, 11, 20)
    raw = [
        {
            "tournament": {"id": 199, "name": "Grand Slam of Darts 2026, Group A"},
            "player1": {"name": "Player One"},
            "player2": {"name": "Player Two"},
            "match_date": "2026-11-20T18:00:00Z",
            "status": "scheduled",
            "round_name": "Round of 32",
        },
        {
            "tournament": {"id": 199, "name": "Grand Slam of Darts 2026, Group A"},
            "player1": {"name": "Player Three"},
            "player2": {"name": "Player Four"},
            "match_date": "2026-11-20T19:00:00Z",
            "status": "scheduled",
            "round_name": "",
        },
    ]

    fixtures = ft.normalize_fixtures(raw, today)

    assert len(fixtures) == 2
    assert {fixture["round"] for fixture in fixtures} == {"last_32"}
    assert {fixture["round_label"] for fixture in fixtures} == {"Letzte 32"}


def test_ambiguous_rounds_are_not_inferred():
    today = date(2026, 11, 20)
    raw = [
        {
            "tournament": {"id": 199, "name": "Grand Slam of Darts 2026, Group A"},
            "player1": {"name": "Player One"},
            "player2": {"name": "Player Two"},
            "match_date": "2026-11-20T18:00:00Z",
            "status": "scheduled",
            "round_name": "Semi-final",
        },
        {
            "tournament": {"id": 199, "name": "Grand Slam of Darts 2026, Group A"},
            "player1": {"name": "Player Three"},
            "player2": {"name": "Player Four"},
            "match_date": "2026-11-20T20:00:00Z",
            "status": "scheduled",
            "round_name": "Final",
        },
        {
            "tournament": {"id": 199, "name": "Grand Slam of Darts 2026, Group A"},
            "player1": {"name": "Player Five"},
            "player2": {"name": "Player Six"},
            "match_date": "2026-11-20T19:00:00Z",
            "status": "scheduled",
            "round_name": "",
        },
    ]

    fixtures = ft.normalize_fixtures(raw, today)
    by_players = {tuple(fixture["players"]): fixture for fixture in fixtures}

    assert by_players[("Player Five", "Player Six")]["round"] == ""
    assert by_players[("Player Five", "Player Six")]["round_label"] == ""


def test_european_tour_long_name_matches_calendar_event():
    today = date(2027, 2, 12)
    calendar = [
        {
            "start": "2027-02-12",
            "end": "2027-02-14",
            "titel": "PDC European Tour",
            "details": "1, Kiel",
            "url": "https://www.darts1.de/european-tour/baltic-sea-darts-open.php",
            "kategorie": "pdc",
            "event": "European Darts Open",
        }
    ]
    raw = [
        {
            "tournament": {
                "id": 160,
                "name": "European Tour 10 - European Darts Open 2026",
                "category": "pdc_euro",
            },
            "player1": {"name": "Player One"},
            "player2": {"name": "Player Two"},
            "match_date": "2027-02-12T18:00:00Z",
            "status": "scheduled",
            "round_name": "Round of 32",
        }
    ]

    fixtures = ft.normalize_fixtures(raw, today)
    fixtures = ft.select_fixtures(fixtures, calendar, today)
    fixtures = ft.enrich_fixtures(fixtures, calendar)

    assert len(fixtures) == 1
    assert fixtures[0]["round_label"] == "Letzte 32"
    assert fixtures[0]["url"].endswith("baltic-sea-darts-open.php")


def test_fetch_fixtures_uses_bzzoiro_token(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"results": []}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = {
            key.lower(): value for key, value in request.header_items()
        }
        return FakeResponse()

    monkeypatch.setenv("BZZOIRO_API_KEY", "test-token")
    monkeypatch.setattr(ft.urllib.request, "urlopen", fake_urlopen)

    assert ft.fetch_fixtures(date(2026, 12, 17)) == []
    assert captured["url"].startswith(
        "https://sports.bzzoiro.com/darts/api/v2/matches/?"
    )
    assert "date_from=2026-12-16" in captured["url"]
    assert "date_to=2026-12-24" in captured["url"]
    assert captured["headers"]["authorization"] == "Token test-token"


def test_fetch_fixtures_without_key_warns(monkeypatch, capsys):
    monkeypatch.delenv("BZZOIRO_API_KEY", raising=False)

    assert ft.fetch_fixtures(date(2026, 12, 17)) == []
    assert "BZZOIRO_API_KEY nicht gesetzt" in capsys.readouterr().out


def test_future_only_tournament_is_ignored():
    today = date(2026, 12, 17)
    fixtures = ft.normalize_fixtures(data("bzzoiro", "2026-12-17.json"), today)

    assert ft.select_fixtures(fixtures, ranges("future_only"), today) == []


def test_tomorrow_starting_tournament_is_selected():
    today = date(2026, 12, 17)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "tomorrow_fallback.json"), today
    )
    tomorrow_ranges = [
        {
            "start": "2026-12-18",
            "end": "2026-12-20",
            "titel": "PDC World Championship 2027",
            "details": "London",
            "url": "https://www.darts1.de/dart-wm/dart-wm-teilnehmer.php",
            "kategorie": "pdc",
        }
    ]

    selected = ft.select_fixtures(fixtures, tomorrow_ranges, today)

    assert len(selected) == 1
    assert selected[0]["date"] == "2026-12-18"


def test_select_keeps_today_preference_for_tomorrow_games():
    today = date(2026, 11, 20)
    fixtures = [
        {
            "competition": "PDC Grand Slam of Darts",
            "date": "2026-11-20",
            "start": "20:00",
            "time_tbd": False,
            "players": ["A", "B"],
        },
        {
            "competition": "PDC Grand Slam of Darts",
            "date": "2026-11-21",
            "start": "20:00",
            "time_tbd": False,
            "players": ["C", "D"],
        },
    ]

    selected = ft.select_fixtures(fixtures, ranges("grand_slam_2026"), today)

    assert len(selected) == 1
    assert selected[0]["date"] == "2026-11-20"


def test_next_matchday_after_gap_is_selected():
    today = date(2026, 12, 25)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "next_matchday_gap.json"), today
    )
    selected = ft.select_fixtures(fixtures, ranges("wm_2026"), today)

    assert len(selected) == 2
    assert all(fixture["date"] == "2026-12-27" for fixture in selected)
    assert {fixture["start"] for fixture in selected} == {"13:45", "20:15"}


def test_next_tournament_within_lookahead_is_selected():
    today = date(2026, 12, 25)
    upcoming_ranges = [
        {
            "start": "2026-12-28",
            "end": "2026-12-30",
            "titel": "PDC World Championship 2027",
            "details": "London",
            "url": "https://www.darts1.de/dart-wm/dart-wm-teilnehmer.php",
            "kategorie": "pdc",
        }
    ]
    fixtures = ft.normalize_fixtures(
        data("scenarios", "next_matchday_gap.json"), today
    )
    selected = ft.select_fixtures(fixtures, upcoming_ranges, today)

    assert len(selected) == 1
    assert selected[0]["date"] == "2026-12-28"


def test_no_upcoming_matchday_within_lookahead_returns_empty():
    today = date(2026, 12, 25)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "tomorrow_fallback.json"), today
    )

    assert ft.select_fixtures(fixtures, ranges("wm_2026"), today) == []
    future_only = [
        {
            "start": "2027-01-02",
            "end": "2027-01-05",
            "titel": "PDC Q-School",
            "details": "Milton Keynes",
            "url": "",
            "kategorie": "pdc",
        }
    ]
    assert ft._select_target_ranges(future_only, today) == []


def test_repeated_times_mark_whole_day_provisional():
    today = date(2026, 12, 27)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "provisional_times.json"), today
    )
    provisional = [f for f in fixtures if f["date"] == "2026-12-27"]
    fixed = [f for f in fixtures if f["date"] == "2026-12-28"]

    assert len(provisional) == 4
    assert all(fixture["time_tbd"] for fixture in provisional)
    assert {fixture["start"] for fixture in provisional} == {"13:30", "16:45"}
    assert len(fixed) == 2
    assert all(not fixture["time_tbd"] for fixture in fixed)
    assert {fixture["start"] for fixture in fixed} == {"13:45", "15:15"}


def test_same_time_in_different_competitions_is_not_provisional():
    today = date(2026, 12, 27)
    raw = [
        {
            "tournament": {"id": 1, "name": "Tournament A"},
            "player1": {"name": "Player One"},
            "player2": {"name": "Player Two"},
            "match_date": "2026-12-27T12:30:00+00:00",
            "status": "scheduled",
            "round_name": "Round of 32",
        },
        {
            "tournament": {"id": 2, "name": "Tournament B"},
            "player1": {"name": "Player Three"},
            "player2": {"name": "Player Four"},
            "match_date": "2026-12-27T12:30:00+00:00",
            "status": "scheduled",
            "round_name": "Round of 32",
        },
    ]

    fixtures = ft.normalize_fixtures(raw, today)

    assert len(fixtures) == 2
    assert all(not fixture["time_tbd"] for fixture in fixtures)
