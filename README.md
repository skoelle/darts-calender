# 🎯 Darts Kalender

Ein schlanker Turnierkalender für die PDC-Saison — als Webseite, als JSON und als
abonnierbarer ICS-Kalender. Die Termine werden automatisch eingesammelt und täglich
neu aufgebaut.

## ✨ Funktionen

- 📅 **Karten- und Tabellenansicht** mit Umschalter
- 🔴 **Matchday-Status**: Turniertage, Countdown und "Als nächstes"-Liste
- 🎯 **Matchday-Spiele**: an Spieltagen die konkreten Paarungen des Tages,
  sonst die des nächsten Spieltags innerhalb von 7 Tagen
  (via [Bzzoiro Sports Data](https://sports.bzzoiro.com/docs/darts/))
- 🏷️ **Filter** nach Sender und Serie (Majors, European Tour, World Series …)
- 🏆 **Order of Merit** direkt verlinkt — aus der Saison-Karte und im Hero bei
  Majors und European-Tour-Events
- 📺 **Live-Stream-Button** im Hero an Matchdays für SPORT1 und Pluto.TV
- 📆 **ICS-Abo** (`webcal://`) inklusive Kopier- und Download-Button
- 📱 **Responsive** Layout mit Burger-Menü auf kleinen Bildschirmen
- 🚀 **Automatischer Build** per GitHub Action inklusive Deploy

## 🖼️ Screenshots

Kartenansicht:

![Kartenansicht](docs/screenshot-karten.png)

Tabellenansicht:

![Tabellenansicht](docs/screenshot-tabelle.png)

## 📦 Ausgaben

| Datei        | Zweck                                   |
| ------------ | --------------------------------------- |
| `index.html` | Webseite mit eingebetteten Termindaten  |
| `darts.json` | Rohdaten als JSON                       |
| `darts.ics`  | Kalender zum Abonnieren oder Importieren |
| `fixtures.json` | Matchday-Spiele des Tages bzw. nächsten Spieltags als JSON |

## 🛠️ Nutzung

```bash
python3 -m venv .venv      # optional, nur Standardbibliothek nötig
./run.sh
```

Das Zielverzeichnis ist standardmässig `dist/` und lässt sich über die
Umgebungsvariable `OUT_DIR` überschreiben:

```bash
OUT_DIR=/pfad/zum/ziel ./run.sh
```

Alternativ kann eine lokale `.env` im Projektverzeichnis angelegt werden;
`run.sh` lädt sie automatisch. Eine explizit gesetzte Umgebungsvariable hat
Vorrang vor der `.env`. Vorlage: [`.env.example`](.env.example) — die `.env`
selbst ist per `.gitignore` ausgeschlossen.

```bash
cp .env.example .env
```

Alternativ direkt:

```bash
python3 fetch_termine.py --out-dir dist --html-out dist/index.html
```

Optionen wie `--source`, `--et-source` oder `--layout` erlaubt die Arbeit mit
lokalen Kopien; ein Blick in `--help` lohnt sich.

## 🧪 Tests

Die Bzzoiro-Antworten und Sonderfälle sind als synthetische Fixtures unter
`tests/fixtures/` abgelegt. Die Testabhängigkeit wird im venv installiert:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

## 🎯 Matchday-Spiele

An Spieltagen werden zusätzlich die konkreten Paarungen des Tages aus der
[Bzzoiro Darts API](https://sports.bzzoiro.com/docs/darts/) geladen und unter dem
Hero angezeigt. Das Panel erscheint nur, wenn heute ein Turnier aus dem
darts1-Kalender läuft oder innerhalb der nächsten 7 Tage eines startet;
andernfalls werden die Matchday-Spiele übersprungen und kein API-Abruf
ausgeführt. Maßgeblich ist das aktive bzw. nächste startende Turnier: Es werden
nur API-Spiele angezeigt, die sich diesem Turnier zuordnen lassen **und** deren
Datum innerhalb des Turnierzeitraums liegt. Beendete Partien werden
ausgeblendet. Gibt es für heute keine laufenden oder geplanten Spiele, zeigt
die Seite stattdessen die Partien des frühesten kommenden Spieltags innerhalb
von 7 Tagen (Überschrift „Nächster Spieltag“ mit Datum); das kann auch das
nächste Kalender-Turnier sein. Die Anstosszeiten werden nach Europe/Berlin
umgerechnet; jede Zeile verlinkt die passende Turnierseite bei darts1.de
inklusive Ergebnisse. Die Karten nennen die Runde (z. B. Halbfinale, Finale).
Kommt innerhalb desselben Wettbewerbs und Tages eine Uhrzeit mehrfach vor,
gelten alle Partien dieses Tages als zeitlich noch nicht bestätigt: Die
API-Zeit bleibt als „ca. HH:MM“ sichtbar, dazu erscheint der Hinweis
„Uhrzeiten noch nicht bestätigt“. Wettbewerbe mit „Women“ im Namen werden im Matchday-Panel nicht
angezeigt. Lässt sich ein API-Wettbewerb keinem Kalender-Turnier zuordnen,
bleibt das Panel leer und der Build loggt eine Warnung, statt ein falsches
Turnier anzuzeigen. Dafür wird der API-Key in der Umgebungsvariable
`BZZOIRO_API_KEY` erwartet:

```bash
BZZOIRO_API_KEY="..." ./run.sh
```

Ohne Key oder bei API-Fehlern läuft der Build normal weiter, es werden nur
keine Spiele eingeblendet. Für Tests gibt es `--fixtures-source <datei.json>`
(lokale API-Antwort) und `--no-fixtures`. Der kostenlose Tarif erlaubt 100
Anfragen pro Tag.

## 🗂️ Aufbau

- `fetch_termine.py` — Abruf, Aufbereitung, JSON- und ICS-Erzeugung
- `layout.html` — Template der Webseite, wird mit den Termindaten befüllt
- `blacklist.txt` — Einträge, die nicht übernommen werden
- `run.sh` — Build-Skript für den täglichen Lauf
- `scripts/trigger-deploy.sh` — stößt den GitHub-Workflow per `workflow_dispatch` an
- `scripts/install-timers.sh` — richtet den systemd-User-Timer dafür ein
- `.github/` — Workflow für Build und Deploy

## ⏰ Pünktlicher Deploy-Trigger

GitHub plant `schedule`-Workflows nur „best effort": Bei hoher Last und für
Public-Repos werden sie teils um mehrere Stunden verzögert. Damit die Seite
verlässlich früh aktuell ist, wird der Workflow zusätzlich per
`workflow_dispatch` angestoßen — ein Dispatch startet sofort, ohne
Scheduler-Stau.

Auf dem Dev-Host richtet `scripts/install-timers.sh` dafür einen
systemd-User-Timer ein, der `scripts/trigger-deploy.sh` täglich um 03:00 und
09:00 (Europe/Berlin) ausführt. Der Morgenlauf hält den Kalender früh aktuell;
der Lauf um 09:00 aktualisiert die Matchday-Partien, sobald die API ihre
Uhrzeiten präzisiert hat:

```bash
./scripts/install-timers.sh
```

Das Script legt `~/.config/systemd/user/darts-dispatch.{service,timer}` an und
aktiviert den Timer. Voraussetzung ist ein angemeldetes `gh` mit
`workflow`-Scope. Läuft der Host zur geplanten Zeit nicht, holt
`Persistent=true` den Lauf beim nächsten Start nach. Der `schedule`-Eintrag im
Workflow bleibt als Sicherheitsnetz bestehen, falls der Host mehrere Tage nicht
läuft — Doppelläufe sind dabei unkritisch.

Logs:

```bash
journalctl --user -u darts-dispatch.service -n 50
```

## ⚠️ Hinweis

Die Termine werden automatisch übernommen und ohne Gewähr bereitgestellt.
Terminverschiebungen der Veranstalter sind jederzeit möglich.

## 🤖 Robots.txt

Vor jedem Abruf wird die `robots.txt` des Ziel-Hosts ausgewertet (RFC 9309).
Geprüft werden sowohl die passende `User-agent`-Gruppe (Produkt-Token
`darts-calender`, sonst `*`) als auch der Pfad inklusive Wildcards (`*`, `$`)
und Longest-Match. Auch Weiterleitungsziele werden geprüft.

- `4xx` auf `robots.txt`: Zugriff auf den Host gilt als erlaubt.
- `5xx`, Timeout oder Netzwerkfehler: Der Lauf bricht mit Fehlercode und
  Meldung ab (RFC: „unreachable“ = komplett gesperrt).
- Gesperrte URL: Abbruch mit klarer Fehlermeldung, kein Deploy.

## License

Licensed under the [MIT License](LICENSE) - Copyright (c) 2026 Stefan Koelle (https://stefankoelle.de)
