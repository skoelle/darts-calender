#!/usr/bin/env python3
# Copyright (c) 2026 Stefan Koelle (https://stefankoelle.de)
# Licensed under the MIT License. See LICENSE file in project root for details.
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://www.darts1.de/termine/termine.php"
ET_OVERVIEW_URL = "https://www.darts1.de/european-tour/european-tour.php"
ET_ARCHIVE_URL = "https://www.darts1.de/european-tour/european-tour-{year}.php"
USER_AGENT = "darts-calender/0.1 (+https://www.moonweb.org/darts/; Darts-Turnierkalender, taeglicher Abruf)"
ROBOTS_TOKEN = USER_AGENT.split("/")[0].strip().lower()
ROBOTS_MAX_BYTES = 500 * 1024
CATEGORY = "pdc"
DEFAULT_BLACKLIST = Path(__file__).resolve().parent / "blacklist.txt"
FIXTURES_API_URL = "https://api.dartsapi.com/v1/fixtures"
ROUND_LABELS = {
    "last_128": "Letzte 128",
    "last_64": "Letzte 64",
    "last_32": "Letzte 32",
    "last_32_group": "Gruppenphase",
    "last_16": "Achtelfinale",
    "quarter_final": "Viertelfinale",
    "semi_final": "Halbfinale",
    "final": "Finale",
}
ROUND_RANK = {
    "last_128": 1,
    "last_64": 2,
    "last_32": 3,
    "last_32_group": 0,
    "last_16": 4,
    "quarter_final": 5,
    "semi_final": 6,
    "final": 7,
}

DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})\s*(.*)$", re.DOTALL)
ET_ROW_RE = re.compile(r"<tr>(.*?)</tr>", re.DOTALL)
ET_NUMBER_RE = re.compile(r"PDC European Tour\s+(\d+)")
ET_RANGE_RE = re.compile(
    r"(\d{1,2})\.(\d{1,2})\.\s*bis\s*(\d{1,2})\.(\d{1,2})\.(\d{4})"
)
ET_LINK_RE = re.compile(
    r'href="(https://www\.darts1\.de/european-tour/[^"]+\.php)"[^>]*'
    r'title="([^"]*)"'
)
ET_GENERIC_URL_RE = re.compile(r"/european-tour(?:-\d{4})?\.php$")
WS_URL_RE = re.compile(r"/world-series/")
TOMORROW_COMPETITION_RE = re.compile(r"^tomorrow'?s matches$", re.IGNORECASE)
FIXTURE_EXCLUDE_PATTERNS = ("women",)


def is_world_series(item):
    if WS_URL_RE.search(item.get("url") or ""):
        return True
    titel = item["titel"]
    return "Darts Masters" in titel or "World Series" in titel

SPORT1 = "SPORT1"
PROSIEBEN = "ProSiebenSat.1"
PLUTO = "Pluto.TV"
SPORT1_ODER_PLUTO = "SPORT1 oder Pluto.TV"

STREAM_URLS = {
    SPORT1: "https://www.sport1.de/tv-video/tv",
    PLUTO: "https://pluto.tv/gsa/watch/live-tv/28930/",
}


def _wm_2026(item):
    return "Darts-WM" in item["titel"] and item["end"] <= "2027-01-03"


def _wm_ab_2027(item):
    return (
        "Darts-WM" in item["titel"]
        and "2027-12-01" <= item["start"] <= "2032-12-31"
    )


def _players_finals(item):
    return "Players Championship" in item["titel"] and "Finals" in item["details"]


def _ab_2027(item):
    return item["start"] >= "2027-01-01"


def _players_finals_ab_2027(item):
    return _ab_2027(item) and _players_finals(item)


def _prosieben_ab_2027(item):
    if not _ab_2027(item) or item["start"] > "2032-12-31":
        return False
    text = f"{item['titel']} {item.get('event', '')}"
    return any(
        name in text
        for name in (
            "World Matchplay",
            "World Cup",
            "European Championship",
            "German Darts Grand Prix",
        )
    )


def _sport1_titel(item):
    text = f"{item['titel']} {item.get('event', '')}"
    return any(
        name in text
        for name in (
            "Premier League",
            "Grand Slam of Darts",
            "UK Open",
            "World Grand Prix",
            "The Masters",
            "World Masters",
            "German Open",
            "Super League",
        )
    )


def _sport1_oder_pluto(item):
    text = f"{item['titel']} {item.get('event', '')}"
    return "European Tour" in text or "German Darts Open" in text


SENDER_RULES = [
    ("wm_2026", _wm_2026, SPORT1),
    ("wm_ab_2027", _wm_ab_2027, PROSIEBEN),
    ("world_series_finals", lambda i: "World Series of Darts Finals" in i["titel"], SPORT1),
    ("players_finals_ab_2027", _players_finals_ab_2027, SPORT1),
    ("players_finals", _players_finals, PLUTO),
    ("prosieben_ab_2027", _prosieben_ab_2027, PROSIEBEN),
    ("sport1_titel", _sport1_titel, SPORT1),
    ("world_series", lambda i: i.get("serie") == "world_series", SPORT1_ODER_PLUTO),
    ("sport1_oder_pluto", _sport1_oder_pluto, SPORT1_ODER_PLUTO),
    ("fallback", lambda i: True, PLUTO),
]


def classify_sender(item):
    for _name, predicate, sender in SENDER_RULES:
        if predicate(item):
            return sender
    return PLUTO


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


def parse_et_deeplinks(html):
    mapping = {}
    ambiguous = set()
    for row in ET_ROW_RE.findall(html):
        if "European Tour" not in row:
            continue
        range_match = ET_RANGE_RE.search(row)
        if not range_match:
            continue
        day1, month1, day2, month2, year = range_match.groups()
        try:
            start = date(int(year), int(month1), int(day1))
            end = date(int(year), int(month2), int(day2))
        except ValueError:
            continue
        if end < start:
            continue
        link = None
        for href, title in ET_LINK_RE.findall(row):
            if ET_GENERIC_URL_RE.search(href):
                continue
            link = {"url": href, "name": normalize(title)}
            break
        if link is None:
            continue
        key = (start.isoformat(), end.isoformat())
        if key in mapping and mapping[key]["url"] != link["url"]:
            ambiguous.add(key)
            continue
        mapping[key] = link

    for key in ambiguous:
        mapping.pop(key, None)
    return mapping


def resolve_et_url(item, mapping):
    if "European Tour" not in item["titel"]:
        return None
    if not ET_GENERIC_URL_RE.search(item["url"]):
        return None
    return mapping.get((item["start"], item["end"])) or mapping.get(item["start"])


def load_et_mapping(overview_html, archive_htmls=None):
    sources = []
    if overview_html is not None:
        sources.append(overview_html)
    if archive_htmls:
        for html in archive_htmls:
            if html is not None:
                sources.append(html)

    combined = {}
    for html in sources:
        for key, link in parse_et_deeplinks(html).items():
            combined.setdefault(key, link)
    return combined


def enrich_with_et_deeplinks(ranges, overview_html, archive_htmls):
    mapping = load_et_mapping(overview_html, archive_htmls)
    resolved = 0
    unresolved = []
    for item in ranges:
        if "European Tour" not in item["titel"]:
            continue
        if not ET_GENERIC_URL_RE.search(item["url"]):
            continue
        hit = resolve_et_url(item, mapping)
        if hit:
            item["uebersicht_url"] = item["url"]
            item["url"] = hit["url"]
            item["event"] = hit["name"]
            resolved += 1
        else:
            unresolved.append(item)

    for item in ranges:
        item["sender"] = classify_sender(item)

    return resolved, unresolved


def load_blacklist(path):
    if not path.exists():
        print(f"Warnung: Blacklist nicht gefunden: {path}")
        return []
    patterns = []
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        patterns.append(entry.casefold())
    return patterns


def apply_blacklist(ranges, patterns):
    if not patterns:
        return list(ranges), []
    kept = []
    removed = []
    for item in ranges:
        titel = item["titel"].casefold()
        if any(pattern in titel for pattern in patterns):
            removed.append(item)
        else:
            kept.append(item)
    return kept, removed


class TerminParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.spans = []
        self._cur = None
        self._in_anchor = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "span":
            match = re.search(r"\b([a-z]+)\s+box\b", attrs.get("class", ""))
            if match:
                self._cur = {
                    "kategorie": match.group(1),
                    "titel": "",
                    "rest": "",
                    "url": "",
                }
        elif tag == "a" and self._cur is not None:
            self._in_anchor = True
            self._cur["url"] = attrs.get("href", "")

    def handle_endtag(self, tag):
        if tag == "span" and self._cur is not None:
            self.spans.append(self._cur)
            self._cur = None
            self._in_anchor = False
        elif tag == "a":
            self._in_anchor = False

    def handle_data(self, data):
        if self._cur is None:
            return
        if self._in_anchor:
            self._cur["titel"] += data
        else:
            self._cur["rest"] += data


def parse_span(span):
    text_rest = normalize(span["rest"])
    match = DATE_RE.match(text_rest)
    if match:
        day, month, year, rest = match.groups()
        try:
            start = date(int(year), int(month), int(day))
        except ValueError:
            return None
        return {
            "datum": start,
            "titel": normalize(span["titel"]),
            "details": normalize(rest).lstrip(",").strip(),
            "url": span["url"],
        }
    if not span["titel"] and text_rest == "bis":
        return {"bis": True}
    return None


def extract_ranges(spans, category):
    entries = []
    for span in spans:
        if span["kategorie"] != category:
            continue
        parsed = parse_span(span)
        if parsed is not None:
            entries.append(parsed)

    ranges = []
    used = set()
    index = 0
    while index + 2 < len(entries):
        first, marker, last = entries[index], entries[index + 1], entries[index + 2]
        if (
            "datum" in first
            and marker.get("bis")
            and "datum" in last
            and last["datum"] >= first["datum"]
        ):
            ranges.append(
                {
                    "start": first["datum"].isoformat(),
                    "end": last["datum"].isoformat(),
                    "titel": first["titel"] or last["titel"],
                    "details": first["details"] or last["details"],
                    "url": first["url"] or last["url"],
                    "kategorie": category,
                }
            )
            used.update((index, index + 1, index + 2))
            index += 3
        else:
            index += 1

    for index, first in enumerate(entries):
        if index in used or "datum" not in first:
            continue
        if index + 1 >= len(entries) or index + 1 in used:
            continue
        last = entries[index + 1]
        if "datum" not in last:
            continue
        if first["titel"] != last["titel"] or first["details"] != last["details"]:
            continue
        if (last["datum"] - first["datum"]).days != 1:
            continue
        ranges.append(
            {
                "start": first["datum"].isoformat(),
                "end": last["datum"].isoformat(),
                "titel": first["titel"],
                "details": first["details"],
                "url": first["url"] or last["url"],
                "kategorie": category,
            }
        )
        used.update((index, index + 1))

    for item in ranges:
        if is_world_series(item):
            item["serie"] = "world_series"
        item["sender"] = classify_sender(item)

    ranges.sort(key=lambda item: (item["start"], item["end"], item["titel"]))
    return ranges


def ics_escape(text):
    return (
        str(text)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def ics_fold(line):
    encoded = line.encode()
    if len(encoded) <= 75:
        return [line]
    parts = []
    current = b""
    limit = 75
    for char in line:
        chunk = char.encode()
        if len(current) + len(chunk) > limit:
            parts.append(current.decode("utf-8"))
            current = b" "
            limit = 75
        current += chunk
    if current:
        parts.append(current.decode("utf-8"))
    return parts


def build_ics(ranges, calendar_name):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//darts-calender//Darts Kalender//DE",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{ics_escape(calendar_name)}",
        "X-WR-TIMEZONE:Europe/Berlin",
    ]
    for item in ranges:
        start = date.fromisoformat(item["start"])
        end = date.fromisoformat(item["end"]) + timedelta(days=1)
        sender = item.get("sender", "")
        summary = item["titel"]
        if item["details"]:
            summary = f"{summary}, {item['details']}"
        event = item.get("event", "")
        if event and event not in summary:
            summary = f"{summary} \u2013 {event}"
        if sender:
            summary = f"{summary} [{sender}]"
        digest = hashlib.sha1(
            f"{item['start']}|{item['end']}|{item['titel']}".encode()
        ).hexdigest()
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{digest}@darts-calender",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
                f"SUMMARY:{ics_escape(summary)}",
            ]
        )
        description = summary
        if item["url"]:
            description = f"{description}\nDetails und Quelle: {item['url']}"
        stream_url = STREAM_URLS.get(sender)
        if stream_url:
            description = f"{description}\nLive-Stream: {stream_url}"
        lines.append(f"DESCRIPTION:{ics_escape(description)}")
        if sender:
            categories = ",".join(
                ics_escape(part.strip()) for part in sender.split(" oder ")
            )
            lines.append(f"CATEGORIES:{categories}")
        if item["url"]:
            lines.append(f"URL:{item['url']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")

    folded = []
    for line in lines:
        folded.extend(ics_fold(line))
    return "\r\n".join(folded) + "\r\n"


class RobotsDisallowed(OSError):
    def __init__(self, url, host, reason):
        self.url = url
        self.host = host
        self.reason = reason
        super().__init__(
            f"Zugriff laut robots.txt untersagt: {url} ({host}: {reason})"
        )


def _robots_pattern_regex(pattern):
    parts = []
    for index, char in enumerate(pattern):
        if char == "*":
            parts.append(".*")
        elif char == "$" and index == len(pattern) - 1:
            parts.append("$")
        else:
            parts.append(re.escape(char))
    return re.compile("^" + "".join(parts))


class RobotsPolicy:
    def __init__(self, rules=None):
        self.rules = rules or []

    @classmethod
    def from_text(cls, text):
        groups = []
        current = None
        in_agents = False
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line:
                in_agents = False
                continue
            key, sep, value = line.partition(":")
            if not sep:
                continue
            key = key.strip().lower()
            value = value.strip()
            if key == "user-agent":
                if not in_agents:
                    current = []
                    groups.append(current)
                    in_agents = True
                current.append(value.lower())
            elif key in ("allow", "disallow"):
                if current is None:
                    continue
                in_agents = False
                current.append(("allow" if key == "allow" else "disallow", value))

        token = ROBOTS_TOKEN
        specific = []
        specific_matched = False
        wildcard = []
        for group in groups:
            agents = [item for item in group if isinstance(item, str)]
            rules = [item for item in group if isinstance(item, tuple)]
            for agent in agents:
                if agent == "*":
                    wildcard.extend(rules)
                elif agent == token:
                    specific_matched = True
                    specific.extend(rules)
        return cls(specific if specific_matched else wildcard)

    def allows(self, url):
        parsed = urllib.parse.urlparse(url)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        if path == "/robots.txt":
            return True
        if not self.rules:
            return True
        best = None
        for kind, pattern in self.rules:
            if not pattern:
                continue
            regex = _robots_pattern_regex(pattern)
            if not regex.match(path):
                continue
            length = len(pattern)
            allow = kind == "allow"
            if best is None or length > best[0] or (length == best[0] and allow):
                best = (length, allow)
        if best is None:
            return True
        return best[1]


_robots_cache = {}


def load_robots_policy(url):
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    host = parsed.netloc
    if origin in _robots_cache:
        return _robots_cache[origin]

    robots_url = f"{origin}/robots.txt"
    request = urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(ROBOTS_MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        if 400 <= error.code < 500:
            policy = RobotsPolicy()
        else:
            raise RobotsDisallowed(
                url, host, f"robots.txt nicht abrufbar (HTTP {error.code})"
            ) from error
    except (OSError, ValueError) as error:
        raise RobotsDisallowed(
            url, host, f"robots.txt nicht abrufbar ({error})"
        ) from error
    else:
        policy = RobotsPolicy.from_text(raw.decode("utf-8", errors="replace"))
    _robots_cache[origin] = policy
    return policy


def check_robots(url):
    policy = load_robots_policy(url)
    if not policy.allows(url):
        origin = urllib.parse.urlparse(url).netloc
        raise RobotsDisallowed(url, origin, "Pfad oder User-Agent gesperrt")


def fetch(url):
    check_robots(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        final_url = response.geturl()
        if final_url and final_url != url:
            check_robots(final_url)
        return response.read().decode("utf-8", errors="replace")


def fetch_fixtures(today):
    key = os.environ.get("DARTS_API_KEY", "").strip()
    if not key:
        print("Warnung: DARTS_API_KEY nicht gesetzt, Matchday-Spiele werden uebersprungen")
        return []

    query = urllib.parse.urlencode(
        {
            "from": (today - timedelta(days=1)).isoformat(),
            "to": (today + timedelta(days=1)).isoformat(),
            "limit": 200,
        }
    )
    request = urllib.request.Request(
        f"{FIXTURES_API_URL}?{query}",
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except (OSError, ValueError) as error:
        print(f"Warnung: Matchday-Spiele nicht ladbar: {error}")
        return []
    return normalize_fixtures(payload.get("data") or [], today)


def _fixture_players(item):
    players = [
        (player.get("name") or "").strip() for player in (item.get("players") or [])
    ]
    if len(players) != 2 or not all(players):
        return None
    return players


def _parse_fixture_start(item):
    start = item.get("starts_at")
    if not start:
        return None
    try:
        return datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(
            ZoneInfo("Europe/Berlin")
        )
    except ValueError:
        return None


def _fixture_date(item, local_start):
    if local_start is not None:
        return local_start.date()
    raw_date = item.get("date")
    if not raw_date:
        return None
    try:
        return date.fromisoformat(raw_date)
    except ValueError:
        return None


def _fixture_record(item):
    players = _fixture_players(item)
    if players is None:
        return None
    local_start = _parse_fixture_start(item)
    competition = (item.get("competition") or "").strip()
    return {
        "players": players,
        "key": frozenset(players),
        "competition": competition,
        "competition_id": item.get("competition_id") or "",
        "round": item.get("round") or "",
        "local_start": local_start,
        "date": _fixture_date(item, local_start),
        "date_confirmed": item.get("date_confirmed"),
        "provisional": bool(TOMORROW_COMPETITION_RE.match(competition)),
        "time_tbd": False,
    }


def _resolve_provisional_fixtures(records, today):
    """Ordnet provisorische "Tomorrow's matches" dem echten Fixture zu.

    dartsapi liefert fuer den naechsten Spieltag teils eine generische Gruppe
    ohne Wettbewerb und mit dem Datum des aktuellen Tages. Die Paarungen sind
    aber identisch mit den echten Fixtures des Folgetags, aus denen sich
    Wettbewerb, Runde und Datum uebernehmen lassen.

    Hat das echte Fixture noch keine Uhrzeit (``starts_at`` fehlt), bleibt die
    Uhrzeit der provisorischen Gruppe erhalten (offizielle Anstosszeit ohne
    Werbepause) und die Partie wird auf morgen datiert. Nur wenn auch die
    provisorische Gruppe keine Zeit hat, gilt sie als offen (``time_tbd``).
    """
    tomorrow = today + timedelta(days=1)
    real_by_players = {}
    for record in records:
        if record["provisional"]:
            continue
        real_by_players.setdefault(record["key"], []).append(record)

    for record in records:
        if not record["provisional"]:
            continue

        matches = real_by_players.get(record["key"]) or []
        if not matches:
            record["competition"] = "Morgige Spiele"
            record["date"] = tomorrow
            record["time_tbd"] = record["local_start"] is None
            continue

        if record["date"] is not None:
            best = min(
                matches,
                key=lambda match: (
                    abs((match["date"] - record["date"]).days)
                    if match["date"] is not None
                    else 999,
                    match["date"] or date.max,
                ),
            )
        else:
            best = matches[0]

        record["competition"] = best["competition"]
        record["competition_id"] = best["competition_id"]
        record["round"] = best["round"]
        if best["local_start"] is not None:
            record["local_start"] = best["local_start"]
            record["date"] = best["date"] or tomorrow
        else:
            record["date"] = tomorrow
            record["time_tbd"] = record["local_start"] is None


def _fill_missing_rounds(records):
    """Fuellt fehlende Rundenangaben, wenn sie eindeutig ableitbar sind.

    Vorrunden-Fixtures kommen teils ohne ``round``, waehrend dieselbe
    ``competition_id`` an anderer Stelle die Runde nennt. Geraten wird nur,
    wenn pro Tag oder insgesamt genau eine Runde bekannt ist.
    """
    per_day = {}
    per_competition = {}
    for record in records:
        round_code = record["round"]
        if not round_code or not record["competition_id"]:
            continue
        per_day.setdefault((record["competition_id"], record["date"]), set()).add(
            round_code
        )
        per_competition.setdefault(record["competition_id"], set()).add(round_code)

    for record in records:
        if record["round"] or not record["competition_id"]:
            continue
        same_day = per_day.get((record["competition_id"], record["date"])) or set()
        if len(same_day) == 1:
            record["round"] = next(iter(same_day))
            continue
        known = per_competition.get(record["competition_id"]) or set()
        if len(known) == 1:
            record["round"] = next(iter(known))


def _is_excluded_fixture(record):
    competition = record["competition"].casefold()
    return any(pattern in competition for pattern in FIXTURE_EXCLUDE_PATTERNS)


def _dedupe_fixtures(records):
    selected = {}
    for record in records:
        key = (record["date"], record["key"], record["competition"])
        current = selected.get(key)
        if current is None or (current["provisional"] and not record["provisional"]):
            selected[key] = record
    return list(selected.values())


def normalize_fixtures(raw, today):
    records = [
        record for record in (_fixture_record(item) for item in raw) if record
    ]
    _resolve_provisional_fixtures(records, today)
    _fill_missing_rounds(records)

    available = [
        record
        for record in records
        if not _is_excluded_fixture(record)
        and record["date"] is not None
        and (record["local_start"] is not None or record["time_tbd"])
    ]
    available = _dedupe_fixtures(available)

    fixtures = []
    for record in available:
        round_code = record["round"]
        fixtures.append(
            {
                "competition": record["competition"],
                "competition_id": record["competition_id"],
                "round": round_code,
                "round_label": ROUND_LABELS.get(round_code, round_code),
                "start": (
                    record["local_start"].strftime("%H:%M")
                    if record["local_start"] is not None
                    else ""
                ),
                "date": record["date"].isoformat(),
                "date_confirmed": record["date_confirmed"],
                "time_tbd": record["time_tbd"],
                "provisional": record["provisional"],
                "players": record["players"],
            }
        )
    fixtures.sort(
        key=lambda f: (
            f["date"],
            f["time_tbd"],
            f["start"],
            f["competition"],
            f["players"][0],
        )
    )
    return fixtures


def fix_final_slot(fixtures):
    """Ersetzt falsche API-Namen im Finalslot durch Sieger-Platzhalter.

    dartsapi liefert an Finaltagen gelegentlich ein veraltetes Fixture aus einer
    frueheren Runde, das den Finalslot belegt. Wenn im selben Wettbewerb zwei
    Fixtures der hoechsten Runde davor liegen, sind das die Halbfinals; der
    spaetere Eintrag ist das Finale und wird mit Platzhaltern der Sieger gefuellt.
    """
    groups = {}
    for fixture in fixtures:
        key = (fixture.get("competition_id") or fixture["competition"], fixture["date"])
        groups.setdefault(key, []).append(fixture)

    for group in groups.values():
        timed = [fixture for fixture in group if not fixture.get("time_tbd")]
        if len(timed) < 3:
            continue
        ordered = sorted(timed, key=lambda f: f["start"])
        final = ordered[-1]
        others = ordered[:-1]
        final_rank = ROUND_RANK.get(final["round"], 0)
        max_rank = max((ROUND_RANK.get(f["round"], 0) for f in others), default=0)
        if max_rank <= 0 or final_rank >= max_rank:
            continue
        semis = [f for f in others if ROUND_RANK.get(f["round"], 0) == max_rank]
        if len(semis) != 2:
            continue
        semis.sort(key=lambda f: f["start"])
        for semi in semis:
            semi["round"] = "semi_final"
            semi["round_label"] = ROUND_LABELS["semi_final"]
        final["round"] = "final"
        final["round_label"] = ROUND_LABELS["final"]
        final["competition"] = semis[0]["competition"]
        final["players"] = [
            f"Sieger {semis[0]['players'][0]}/{semis[0]['players'][1]}",
            f"Sieger {semis[1]['players'][0]}/{semis[1]['players'][1]}",
        ]
    return fixtures


def normalize_title(title):
    text = re.sub(r"\s+", " ", title or "").strip().casefold()
    text = re.sub(r"^pdc\s+", "", text)
    text = text.replace("darts-wm", "world championship")
    return re.sub(r"\s+\d{4}$", "", text)


def _range_candidates(item):
    title = normalize_title(item["titel"])
    names = {title} if title else set()
    if "finals" in (item.get("details") or "").casefold() and not title.endswith(
        " finals"
    ):
        names.add(f"{title} finals")
    event = normalize_title(item.get("event") or "")
    if event:
        names.add(event)
    return names


def _select_target_ranges(ranges, today):
    today_iso = today.isoformat()
    active = [
        item for item in ranges if item["start"] <= today_iso <= item["end"]
    ]
    if active:
        return active
    tomorrow_iso = (today + timedelta(days=1)).isoformat()
    return [item for item in ranges if item["start"] == tomorrow_iso]


def select_fixtures(fixtures, ranges, today):
    targets = _select_target_ranges(ranges, today)
    if not targets:
        print("Warnung: Kein aktives oder morgen startendes Kalender-Turnier gefunden")
        return []

    candidates = {}
    for item in targets:
        for name in _range_candidates(item):
            candidates.setdefault(name, []).append(item)

    def within_range(fixture, item):
        return item["start"] <= fixture["date"] <= item["end"]

    matching = []
    for fixture in fixtures:
        target_items = candidates.get(normalize_title(fixture["competition"]))
        if not target_items:
            continue
        if any(within_range(fixture, item) for item in target_items):
            matching.append(fixture)

    today_iso = today.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()
    today_fixtures = [fixture for fixture in matching if fixture["date"] == today_iso]
    tomorrow_fixtures = [
        fixture for fixture in matching if fixture["date"] == tomorrow_iso
    ]
    tomorrow_provisional = [
        fixture for fixture in tomorrow_fixtures if fixture.get("provisional")
    ]
    if today_fixtures:
        selected = today_fixtures + tomorrow_provisional
    else:
        selected = tomorrow_fixtures or today_fixtures
    if not selected:
        titles = ", ".join(item["titel"] for item in targets)
        print(f"Warnung: Keine Matchday-Spiele zum Kalender-Turnier: {titles}")
    return selected


def enrich_fixtures(fixtures, ranges):
    urls = {}
    for item in ranges:
        if not item.get("url"):
            continue
        for name in _range_candidates(item):
            urls.setdefault(name, item["url"])
    for fixture in fixtures:
        key = normalize_title(fixture["competition"])
        fixture["url"] = urls.get(key) or URL
    return fixtures


def js_payload(ranges):
    payload = json.dumps(ranges, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")
    payload = payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return payload


def inject_var(html, name, payload):
    prefix = f"const {name}="
    lines = html.split("\n")
    for index, line in enumerate(lines):
        if not line.startswith(prefix):
            continue
        end = index
        while end < len(lines) and not lines[end].rstrip().endswith("];"):
            end += 1
        if end >= len(lines):
            raise ValueError(f"Zeile '{name}' in Layout nicht abgeschlossen")
        lines[index : end + 1] = [f"{prefix}{payload};"]
        return "\n".join(lines)
    raise ValueError(f"Kein 'const {name}=' im Layout gefunden")


def inject_data(html, payload):
    return inject_var(html, "DATA", payload)


def inject_fixtures(html, payload):
    return inject_var(html, "FIXTURES", payload)


def html_ranges(ranges):
    prepared = []
    for item in ranges:
        entry = dict(item)
        stream_url = STREAM_URLS.get(item.get("sender"))
        if stream_url:
            entry["stream"] = stream_url
        prepared.append(entry)
    return prepared


def build_html(ranges, fixtures, layout_path):
    html = layout_path.read_text(encoding="utf-8")
    html = inject_build_time(html, build_stamp())
    html = inject_data(html, js_payload(html_ranges(ranges)))
    html = inject_fixtures(html, js_payload(fixtures))
    return html


def build_stamp():
    return datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")


def inject_build_time(html, stamp):
    if "__BUILD__" not in html:
        print("Warnung: Kein '__BUILD__'-Platzhalter im Layout gefunden")
        return html
    return html.replace("__BUILD__", stamp)


def main():
    parser = argparse.ArgumentParser(
        description="Liest PDC-Zeitraeume (Start/bis/Ende) von darts1.de aus."
    )
    parser.add_argument("--url", default=URL)
    parser.add_argument("--source", type=Path, help="Lokale HTML-Datei statt Download")
    parser.add_argument(
        "--et-source", type=Path, help="Lokale HTML-Datei der European-Tour-Uebersicht"
    )
    parser.add_argument(
        "--et-archive-source",
        type=Path,
        action="append",
        default=[],
        help="Lokale HTML-Datei einer European-Tour-Archivseite (mehrfach moeglich)",
    )
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument(
        "--layout",
        type=Path,
        default=Path(__file__).resolve().parent / "layout.html",
        help="HTML-Vorlage mit 'const DATA='",
    )
    parser.add_argument(
        "--html-out", type=Path, help="Zieldatei fuer die HTML-Ausgabe"
    )
    parser.add_argument(
        "--blacklist",
        type=Path,
        default=DEFAULT_BLACKLIST,
        help="Datei mit auszuschliessenden Termin-Titeln (Substring je Zeile)",
    )
    parser.add_argument(
        "--no-blacklist",
        action="store_true",
        help="Blacklist-Filterung deaktivieren",
    )
    parser.add_argument(
        "--fixtures-source",
        type=Path,
        help="Lokale JSON-Datei mit dartsapi.com-Fixtures statt API-Abruf",
    )
    parser.add_argument(
        "--no-fixtures",
        action="store_true",
        help="Matchday-Spiele nicht abrufen",
    )
    parser.add_argument("--category", default=CATEGORY)
    args = parser.parse_args()

    if args.source:
        html = args.source.read_text(encoding="utf-8")
    else:
        html = fetch(args.url)

    html_parser = TerminParser()
    html_parser.feed(html)
    ranges = extract_ranges(html_parser.spans, args.category)

    blacklist_patterns = []
    if not args.no_blacklist:
        blacklist_patterns = load_blacklist(args.blacklist)
    ranges, removed = apply_blacklist(ranges, blacklist_patterns)

    et_has_entries = any(
        "European Tour" in item["titel"]
        and ET_GENERIC_URL_RE.search(item["url"] or "")
        for item in ranges
    )

    resolved = 0
    unresolved = []
    if et_has_entries:
        if args.et_source:
            et_html = args.et_source.read_text(encoding="utf-8")
        else:
            try:
                et_html = fetch(ET_OVERVIEW_URL)
            except RobotsDisallowed:
                raise
            except OSError as error:
                print(f"Warnung: European-Tour-Uebersicht nicht ladbar: {error}")
                et_html = None

        archive_htmls = []
        for path in args.et_archive_source:
            archive_htmls.append(path.read_text(encoding="utf-8"))
        if not args.et_source and not archive_htmls:
            years = sorted({item["start"][:4] for item in ranges})
            for year in years:
                try:
                    archive_htmls.append(fetch(ET_ARCHIVE_URL.format(year=year)))
                except RobotsDisallowed:
                    raise
                except OSError:
                    continue

        resolved, unresolved = enrich_with_et_deeplinks(ranges, et_html, archive_htmls)
    else:
        for item in ranges:
            item["sender"] = classify_sender(item)

    today = datetime.now(ZoneInfo("Europe/Berlin")).date()
    fixtures = []
    if not args.no_fixtures:
        if not _select_target_ranges(ranges, today):
            print(
                "Warnung: Kein aktives oder morgen startendes Kalender-Turnier, "
                "Matchday-Spiele werden uebersprungen"
            )
        else:
            if args.fixtures_source:
                try:
                    payload = json.loads(
                        args.fixtures_source.read_text(encoding="utf-8")
                    )
                    fixtures = normalize_fixtures(payload.get("data") or [], today)
                except (OSError, ValueError) as error:
                    print(f"Warnung: Matchday-Spiele aus Datei nicht lesbar: {error}")
            else:
                fixtures = fetch_fixtures(today)
            fixtures = select_fixtures(fixtures, ranges, today)
            fixtures = fix_final_slot(fixtures)
            fixtures = enrich_fixtures(fixtures, ranges)

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "darts.json"
    ics_path = out_dir / "darts.ics"
    fixtures_path = out_dir / "fixtures.json"

    json_path.write_text(
        json.dumps(ranges, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    ics_path.write_text(
        build_ics(ranges, "Darts Kalender"),
        encoding="utf-8",
        newline="",
    )
    fixtures_path.write_text(
        json.dumps(fixtures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    html_path = args.html_out
    html_written = False
    if html_path is not None:
        try:
            html = build_html(ranges, fixtures, args.layout)
        except (OSError, ValueError) as error:
            print(f"Warnung: HTML nicht erzeugt: {error}")
        else:
            html_path.parent.mkdir(parents=True, exist_ok=True)
            html_path.write_text(html, encoding="utf-8", newline="")
            html_written = True

    print(f"Kategorie: {args.category}")
    print(f"Zeitraeume: {len(ranges)}")
    print(f"Matchday-Spiele: {len(fixtures)}")
    for fixture in fixtures:
        print(
            f"  {fixture['start'] or 'offen'}  {fixture['round_label']}  "
            f"{fixture['players'][0]} vs. {fixture['players'][1]}"
        )
    if removed:
        print(f"Blacklist: {len(removed)} Termine entfernt")
        for item in removed:
            print(f"  {item['start']} -> {item['end']}  {item['titel']} {item['details']}")
    if et_has_entries:
        print(f"European-Tour-Deep-Links: {resolved} aufgeloest, {len(unresolved)} offen")
    counts = {}
    for item in ranges:
        counts[item["sender"]] = counts.get(item["sender"], 0) + 1
        event = f" | {item['event']}" if item.get("event") else ""
        print(
            f"  {item['start']} -> {item['end']}  [{item['sender']}]  "
            f"{item['titel']} {item['details']}{event}"
        )
    if unresolved:
        print("Nicht aufgeloeste European-Tour-Termine:")
        for item in unresolved:
            print(f"  {item['start']} -> {item['end']}  {item['titel']} {item['details']}")
    print("Sender:")
    for sender in sorted(counts):
        print(f"  {sender}: {counts[sender]}")
    print(f"JSON: {json_path}")
    print(f"ICS:  {ics_path}")
    print(f"Spiele: {fixtures_path}")
    if html_written:
        print(f"HTML: {html_path}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RobotsDisallowed as error:
        print(f"Fehler: {error}", file=sys.stderr)
        sys.exit(1)
