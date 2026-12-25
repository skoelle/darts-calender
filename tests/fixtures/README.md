# Test-Fixtures (Bzzoiro)

Diese Fixtures bilden die Bzzoiro-Darts-API-Antworten (`GET /darts/api/v2/matches/`)
nach, die in `fetch_termine.py` verarbeitet werden. Alle Dateien sind synthetisch
und enthalten keine API-Keys.

## Struktur

- `bzzoiro/2026-12-17.json` – Beispielantwort mit heute beendeten, laufenden und
  geplanten Partien, morgigen Partien sowie einem Women-Wettbewerb.
- `scenarios/*.json` – kleine Szenarien für Sonderfälle im Bzzoiro-Format
  (`{"results": [...]}`).

| Datei | Sonderfall |
|---|---|
| `scenarios/tomorrow_fallback.json` | Heute nur beendete Partie → morgen geplante Partie wird angezeigt |
| `scenarios/next_matchday_gap.json` | Heute keine Partie → frühester kommender Spieltag (2 Tage später) wird angezeigt |
| `scenarios/provisional_times.json` | Doppelte Uhrzeit markiert ganzen Tag als vorläufig, eindeutige Zeiten bleiben fest |
| `scenarios/women.json` | Women-Wettbewerbe werden ausgeblendet |
| `scenarios/timezone.json` | UTC → Europe/Berlin über Tagesgrenze |
| `scenarios/invalid_players.json` | Partien ohne zwei benannte Spieler werden verworfen |

`ranges.json` enthält passende Kalender-Zeiträume für die Tests.
