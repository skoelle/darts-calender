# Test-Fixtures (dartsapi.com)

Diese Fixtures bilden die dartsapi.com-Antworten nach, die in der Vergangenheit
Sonderbehandlungen in `fetch_termine.py` nötig gemacht haben.

## Echte Rohdaten

- `dartsapi/2026-12-11.json` – vollständige Antwort von `GET /v1/fixtures` mit
  `from=2026-12-10`, `to=2026-12-12`, `limit=200` (abgerufen am 11.12.2026).
  Enthält drei Gruppen:
  - `"Tomorrow's matches"` (8 Partien, Datum 2026-12-10, veraltete Uhrzeiten)
  - `"PDC World Championship"` (dieselben 8 Partien, Datum 2026-12-11, `starts_at: null`)
  - `"PDC World Championship 2027"` (4 Partien mit echten Uhrzeiten am 11.12.)
  Kein API-Key ist in der Datei enthalten.

## Synthetische Szenarien

Die historischen API-Antworten wurden nie gespeichert; `scenarios/*.json` sind
aus den damaligen Commit-Diffs nachgebaute Antworten im gleichen Format
(`{"data": [...]}`).

| Datei | Sonderfall |
|---|---|
| `scenarios/provisional_mapped.json` | `"Tomorrow's matches"` wird per Spielerpaar dem echten Fixture zugeordnet |
| `scenarios/provisional_unmatched.json` | Provisorische Gruppe ohne echtes Fixture → „Morgige Spiele" |
| `scenarios/provisional_stale.json` | Veraltete Uhrzeit + echtes Fixture ohne `starts_at` → morgen mit offizieller Provisoriumszeit |
| `scenarios/women.json` | Women-Wettbewerbe werden ausgeblendet |
| `scenarios/timezone.json` | UTC → Europe/Berlin über Tagesgrenze |
| `scenarios/invalid_players.json` | Fixtures ohne genau zwei benannte Spieler werden verworfen |
| `scenarios/date_confirmed.json` | `date_confirmed: false` wird durchgereicht |

`ranges.json` enthält passende Kalender-Zeiträume für die Tests.
