# Copyright (c) 2026 Stefan Koelle (https://stefankoelle.de)
# Licensed under the MIT License. See LICENSE file in project root for details.
import json
from datetime import date
from pathlib import Path

import fetch_termine as ft

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load(*parts):
    return json.loads(FIXTURES.joinpath(*parts).read_text(encoding="utf-8"))


def data(*parts):
    return load(*parts).get("data") or []


def ranges(name):
    return load("ranges.json")[name]


def test_2026_12_11_snapshot_shows_4_today_and_8_tomorrow_tbd():
    today = date(2026, 12, 11)
    fixtures = ft.normalize_fixtures(data("dartsapi", "2026-12-11.json"), today)
    fixtures = ft.select_fixtures(fixtures, ranges("wm_2026"), today)
    fixtures = ft.fix_final_slot(fixtures)
    fixtures = ft.enrich_fixtures(fixtures, ranges("wm_2026"))

    assert len(fixtures) == 12

    today_fixtures = [f for f in fixtures if f["date"] == "2026-12-11"]
    tomorrow_fixtures = [f for f in fixtures if f["date"] == "2026-12-12"]
    assert len(today_fixtures) == 4
    assert len(tomorrow_fixtures) == 8
    assert all(f["time_tbd"] is False for f in today_fixtures)
    assert all(f["time_tbd"] is False for f in tomorrow_fixtures)
    assert all(f["provisional"] is True for f in tomorrow_fixtures)
    assert all(f["provisional"] is False for f in today_fixtures)
    assert not [f for f in fixtures if f["date"] == "2026-12-10"]

    assert {f["start"] for f in today_fixtures} == {"20:00", "21:00", "22:00", "23:00"}
    assert {f["start"] for f in tomorrow_fixtures} == {
        "13:30",
        "14:30",
        "15:30",
        "16:30",
        "20:00",
        "21:00",
        "22:00",
        "23:00",
    }
    assert {f["round_label"] for f in today_fixtures} == {"Letzte 128"}
    assert {f["round_label"] for f in tomorrow_fixtures} == {"Letzte 128"}
    assert {f["players"][0] for f in today_fixtures} == {
        "Joe Cullen",
        "Max Hopp",
        "Luke Littler",
        "Jeffrey de Graaf",
    }
    assert all(f["url"].endswith("dart-wm-teilnehmer.php") for f in fixtures)


def test_provisional_mapped_to_real_fixture():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "provisional_mapped.json"), today
    )

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["date"] == "2026-11-21"
    assert fixture["start"] == "21:00"
    assert fixture["time_tbd"] is False
    assert fixture["competition"] == "PDC Grand Slam of Darts"
    assert fixture["round"] == "last_16"


def test_provisional_unmatched_becomes_morgige_spiele():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "provisional_unmatched.json"), today
    )

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["date"] == "2026-11-21"
    assert fixture["competition"] == "Morgige Spiele"
    assert fixture["start"] == "20:00"
    assert fixture["time_tbd"] is False
    assert fixture["provisional"] is True


def test_provisional_stale_time_moves_to_tomorrow():
    today = date(2026, 12, 11)
    fixtures = ft.normalize_fixtures(data("scenarios", "provisional_stale.json"), today)

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["date"] == "2026-12-12"
    assert fixture["competition"] == "PDC World Championship"
    assert fixture["round"] == "last_128"
    assert fixture["start"] == "13:30"
    assert fixture["time_tbd"] is False
    assert fixture["provisional"] is True


def test_women_competitions_are_excluded():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(data("scenarios", "women.json"), today)
    fixtures = ft.select_fixtures(fixtures, ranges("grand_slam_2026"), today)

    assert len(fixtures) == 1
    assert fixtures[0]["competition"] == "PDC Grand Slam of Darts"


def test_utc_start_is_converted_across_day_boundary():
    today = date(2026, 12, 11)
    fixtures = ft.normalize_fixtures(data("scenarios", "timezone.json"), today)

    assert len(fixtures) == 1
    fixture = fixtures[0]
    assert fixture["date"] == "2026-12-12"
    assert fixture["start"] == "00:30"
    assert fixture["time_tbd"] is False


def test_invalid_players_are_skipped():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(data("scenarios", "invalid_players.json"), today)

    assert len(fixtures) == 1
    assert fixtures[0]["players"] == ["Gerwyn Price", "Luke Humphries"]


def test_date_confirmed_is_propagated():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(data("scenarios", "date_confirmed.json"), today)

    assert len(fixtures) == 1
    assert fixtures[0]["date_confirmed"] is False


def test_missing_round_is_inferred_from_same_day():
    today = date(2026, 11, 20)
    raw = [
        {
            "competition": "PDC World Championship",
            "competition_id": "cp_x",
            "round": "last_128",
            "date": "2026-11-20",
            "date_confirmed": False,
            "starts_at": None,
            "players": [{"name": "X"}, {"name": "Y"}],
        },
        {
            "competition": "PDC World Championship 2027",
            "competition_id": "cp_x",
            "round": None,
            "date": "2026-11-20",
            "date_confirmed": False,
            "starts_at": "2026-11-20T19:00:00Z",
            "players": [{"name": "A"}, {"name": "B"}],
        },
    ]

    fixtures = ft.normalize_fixtures(raw, today)

    assert len(fixtures) == 1
    assert fixtures[0]["round"] == "last_128"
    assert fixtures[0]["round_label"] == "Letzte 128"


def test_ambiguous_rounds_are_not_inferred():
    today = date(2026, 11, 20)
    raw = [
        {
            "competition": "PDC World Championship",
            "competition_id": "cp_x",
            "round": "semi_final",
            "date": "2026-11-20",
            "date_confirmed": False,
            "starts_at": "2026-11-20T20:00:00Z",
            "players": [{"name": "A"}, {"name": "B"}],
        },
        {
            "competition": "PDC World Championship",
            "competition_id": "cp_x",
            "round": "final",
            "date": "2026-11-20",
            "date_confirmed": False,
            "starts_at": "2026-11-20T22:00:00Z",
            "players": [{"name": "C"}, {"name": "D"}],
        },
        {
            "competition": "PDC World Championship",
            "competition_id": "cp_x",
            "round": None,
            "date": "2026-11-20",
            "date_confirmed": False,
            "starts_at": "2026-11-20T21:00:00Z",
            "players": [{"name": "E"}, {"name": "F"}],
        },
    ]

    fixtures = ft.normalize_fixtures(raw, today)
    by_players = {tuple(f["players"]): f for f in fixtures}

    assert by_players[("E", "F")]["round"] == ""
    assert by_players[("E", "F")]["round_label"] == ""


def test_final_slot_replaces_stale_pairing():
    fixtures = [
        {
            "competition": "PDC Grand Slam of Darts",
            "competition_id": "cp_grandslam",
            "round": "semi_final",
            "round_label": "Halbfinale",
            "start": "20:00",
            "date": "2026-11-20",
            "time_tbd": False,
            "players": ["A", "B"],
        },
        {
            "competition": "PDC Grand Slam of Darts",
            "competition_id": "cp_grandslam",
            "round": "semi_final",
            "round_label": "Halbfinale",
            "start": "21:00",
            "date": "2026-11-20",
            "time_tbd": False,
            "players": ["C", "D"],
        },
        {
            "competition": "PDC Grand Slam of Darts",
            "competition_id": "cp_grandslam",
            "round": "quarter_final",
            "round_label": "Viertelfinale",
            "start": "22:00",
            "date": "2026-11-20",
            "time_tbd": False,
            "players": ["Alt", "Veraltet"],
        },
    ]

    result = ft.fix_final_slot(fixtures)
    by_start = {f["start"]: f for f in result}

    assert by_start["20:00"]["round"] == "semi_final"
    assert by_start["21:00"]["round"] == "semi_final"
    assert by_start["22:00"]["round"] == "final"
    assert by_start["22:00"]["round_label"] == "Finale"
    assert by_start["22:00"]["players"] == ["Sieger A/B", "Sieger C/D"]


def test_final_slot_does_not_mix_days():
    fixtures = [
        {
            "competition": "PDC Grand Slam of Darts",
            "competition_id": "cp_grandslam",
            "round": "semi_final",
            "round_label": "Halbfinale",
            "start": "20:00",
            "date": "2026-11-20",
            "time_tbd": False,
            "players": ["A", "B"],
        },
        {
            "competition": "PDC Grand Slam of Darts",
            "competition_id": "cp_grandslam",
            "round": "semi_final",
            "round_label": "Halbfinale",
            "start": "21:00",
            "date": "2026-11-20",
            "time_tbd": False,
            "players": ["C", "D"],
        },
        {
            "competition": "PDC Grand Slam of Darts",
            "competition_id": "cp_grandslam",
            "round": "quarter_final",
            "round_label": "Viertelfinale",
            "start": "22:00",
            "date": "2026-11-21",
            "time_tbd": False,
            "players": ["E", "F"],
        },
    ]

    result = ft.fix_final_slot(fixtures)
    by_date = {f["date"]: f for f in result}

    assert by_date["2026-11-21"]["round"] == "quarter_final"
    assert by_date["2026-11-21"]["players"] == ["E", "F"]


def test_future_only_tournament_is_ignored():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "provisional_mapped.json"), today
    )

    assert ft.select_fixtures(fixtures, ranges("future_only"), today) == []


def test_tomorrow_starting_tournament_is_selected():
    today = date(2026, 11, 20)
    fixtures = ft.normalize_fixtures(
        data("scenarios", "provisional_mapped.json"), today
    )
    tomorrow_ranges = [
        {
            "start": "2026-11-21",
            "end": "2026-11-22",
            "titel": "PDC Grand Slam of Darts",
            "details": "Wolverhampton",
            "url": "https://www.darts1.de/grand-slam-of-darts/grand-slam-of-darts.php",
            "kategorie": "pdc",
        }
    ]

    selected = ft.select_fixtures(fixtures, tomorrow_ranges, today)

    assert len(selected) == 1
    assert selected[0]["date"] == "2026-11-21"


def test_select_keeps_today_preference_for_timed_tomorrow_games():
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
