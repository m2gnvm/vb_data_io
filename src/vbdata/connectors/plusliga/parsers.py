"""HTML parsers for PlusLiga pages -> source schemas.

Parsers are strict about the structure they depend on: if a required element
is missing they raise :class:`ParseError` instead of returning partial data,
so markup changes on the site show up as visible failures.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from functools import partial
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, Tag

from vbdata.connectors.plusliga.schemas import (
    CareerEntry,
    MatchPage,
    PlayerMatchRow,
    PlayerSeasonPage,
    RosterEntry,
    ScheduleEntry,
    SchedulePage,
    SetRow,
    TeamSeasonPage,
    VenueInfo,
)

WARSAW = ZoneInfo("Europe/Warsaw")

# Second header row of the per-match table on player pages, in order.
PLAYER_MATCH_COLUMNS = [
    "Rozegrane mecze", "Sety", "Suma", "BP", "Bilans",
    "Suma", "Błąd", "As", "Eff%",
    "Suma", "Błąd", "Poz%", "Perf%",
    "Suma", "Błąd", "Blok", "Pkt", "Skut%", "Eff%",
    "Pkt", "Wyblok", "Obrona", "Asysta",
]  # fmt: skip

_TEAM_ID = re.compile(r"/teams/id/(\d+)")
# Player links: /players/id/<id>/... on the men's sites, /zawodnicy/id/<id>/...
# (Polish) on the women's site. Both URL forms serve the same page.
_PLAYER_ID = re.compile(r"/(?:players|zawodnicy)/id/(\d+)")
_PLAYER_LINKS = "a[href*='/players/id/'], a[href*='/zawodnicy/id/']"
_GAME_ID = re.compile(r"/games/id/(\d+)")
_SCORE_PAIR = re.compile(r"(\d+)\s*:\s*(\d+)")


class ParseError(Exception):
    """The page does not have the structure the parser expects."""


# ---------------------------------------------------------------- helpers


def _soup(html: bytes | str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def _text(tag: Tag | None) -> str:
    return " ".join(tag.get_text(" ", strip=True).split()) if tag is not None else ""


def _attr(tag: Tag, name: str) -> str:
    value = tag.get(name)
    if value is None:
        return ""
    return " ".join(value) if isinstance(value, list) else str(value)


def _id_from_href(tag: Tag, pattern: re.Pattern[str]) -> int | None:
    match = pattern.search(_attr(tag, "href"))
    return int(match.group(1)) if match else None


def _int(value: str) -> int | None:
    value = value.strip()
    return int(value) if re.fullmatch(r"[+-]?\d+", value) else None


def _required_int(value: str, what: str) -> int:
    parsed = _int(value)
    if parsed is None:
        raise ParseError(f"expected an integer for {what}, got {value!r}")
    return parsed


def _pct(value: str) -> float | None:
    """'56%' -> 56.0, '-50%' -> -50.0, '33,3333' -> 33.3333, '-' -> None."""
    value = value.strip().removesuffix("%").replace(",", ".")
    try:
        return float(value)
    except ValueError:
        return None


def _date_pl(value: str) -> date | None:
    try:
        return datetime.strptime(value.strip(), "%d.%m.%Y").date()  # noqa: DTZ007
    except ValueError:
        return None


def _datetime_pl(value: str) -> datetime | None:
    """'28.11.2026, 12:00' (Polish local time) -> timezone-aware datetime."""
    try:
        naive = datetime.strptime(value.strip(), "%d.%m.%Y, %H:%M")  # noqa: DTZ007
    except ValueError:
        return None
    return naive.replace(tzinfo=WARSAW)


def _duration_minutes(value: str) -> int | None:
    """'0:35' or '1:05' (h:mm) -> minutes."""
    match = re.fullmatch(r"(\d+):(\d{2})", value.strip())
    return int(match.group(1)) * 60 + int(match.group(2)) if match else None


def _page_title(soup: BeautifulSoup) -> str:
    """The entity name is the first <h1> that is not the section title."""
    for h1 in soup.find_all("h1"):
        if "title" not in (h1.get("class") or []):
            return _text(h1)
    raise ParseError("no entity <h1> found")


def _label_values(soup: BeautifulSoup) -> dict[str, Tag]:
    """Rows shaped <tr><th>Label:</th><td>value</td></tr> -> {label: td}."""
    values: dict[str, Tag] = {}
    for tr in soup.select("tr"):
        ths, tds = tr.select(":scope > th"), tr.select(":scope > td")
        if len(ths) == 1 and len(tds) == 1:
            label = _text(ths[0])
            if label.endswith(":"):
                values.setdefault(label.removesuffix(":"), tds[0])
    return values


def _header_texts(table: Tag) -> list[str]:
    return [_text(th) for th in table.select("thead th")]


# --------------------------------------------------------------- schedule


def parse_schedule(html: bytes | str, tour_id: int) -> SchedulePage:
    soup = _soup(html)
    entries: dict[int, ScheduleEntry] = {}
    # Season games carry data-team; the "latest games" widget does not.
    for section in soup.select("section.ajax-synced-games[data-team]"):
        match_id = _required_int(_attr(section, "data-game-id"), "data-game-id")
        team_ids = [_int(x) for x in _attr(section, "data-team").split(",")]
        teams = section.select(".game-team")
        # Play-off ties can show a second (golden set) score; take the match score.
        scores = [
            section.select_one(f"[data-synced-games-content='{key}']")
            for key in ("setsTeamA", "setsTeamB")
        ]
        when = _text(section.select_one(".game-date > span:not(.game-stage)"))
        # Future matches show only a date until the hour is confirmed.
        match_date, start = _date_pl(when.split(",")[0]), _datetime_pl(when)
        if len(team_ids) != 2 or None in team_ids or len(teams) != 2 or None in scores:
            raise ParseError(f"schedule entry {match_id}: unexpected structure")
        if match_date is None:
            raise ParseError(f"schedule entry {match_id}: missing date")
        phase_codes = [
            c.removeprefix("filterable-content-")
            for c in (section.get("class") or [])
            if c.startswith("filterable-content-")
        ]
        entries[match_id] = ScheduleEntry(
            match_id=match_id,
            phase_code=phase_codes[0] if phase_codes else "",
            phase_label=_text(section.select_one(".game-stage")),
            match_date=match_date,
            start_time=start,
            team_ids=(team_ids[0], team_ids[1]),  # type: ignore[arg-type]
            team_a_name=_text(teams[0]),
            team_b_name=_text(teams[1]),
            team_a_sets=_int(_text(scores[0])),
            team_b_sets=_int(_text(scores[1])),
        )
    if not entries:
        raise ParseError("no season matches found on schedule page")
    return SchedulePage(tour_id=tour_id, entries=sorted(entries.values(), key=lambda e: e.match_id))


# ------------------------------------------------------------------ match


def _parse_sets(soup: BeautifulSoup) -> list[SetRow]:
    for table in soup.select("table"):
        headers = _header_texts(table)
        if headers[:4] != ["Set", "Czas", "Punkty", "Wynik"]:
            continue
        rows: list[SetRow] = []
        for tr in table.select("tbody tr"):
            cells = tr.select(":scope > td")
            if len(cells) < 3:
                continue
            label = _text(cells[0])
            points = _SCORE_PAIR.search(_text(cells[2]))
            if points is None:
                raise ParseError(f"set {label!r}: cannot read points")
            number = _int(label)
            golden = number is None  # e.g. "GS" / "Złoty set"
            rows.append(
                SetRow(
                    set_number=6 if golden else number,  # type: ignore[arg-type]
                    is_golden_set=golden,
                    duration_minutes=_duration_minutes(_text(cells[1])),
                    home_points=int(points.group(1)),
                    away_points=int(points.group(2)),
                )
            )
        return rows
    return []  # match not played yet


def parse_match(html: bytes | str, match_id: int) -> MatchPage:
    soup = _soup(html)
    box = soup.select_one(".game-box-big")
    if box is None:
        raise ParseError("match header (.game-box-big) not found")
    team_links = [a for a in box.select(".game-team a") if _id_from_href(a, _TEAM_ID)]
    scores = [
        box.select_one(f"[data-synced-games-content='{key}']") for key in ("setsTeamA", "setsTeamB")
    ]
    if len(team_links) != 2 or None in scores:
        raise ParseError("match header: expected two teams and two scores")

    info = _label_values(soup)

    def value(label: str) -> str | None:
        tag = info.get(label)
        text = _text(tag)
        return text or None

    mvp_tag = info.get("MVP")
    mvp_link = mvp_tag.select_one(_PLAYER_LINKS) if mvp_tag else None
    venue_name = value("Nazwa")
    capacity = value("Liczba miejsc siedzących w hali")
    attendance = value("Liczba widzów")
    round_ = value("Termin")

    return MatchPage(
        match_id=match_id,
        home_team_id=_id_from_href(team_links[0], _TEAM_ID),  # type: ignore[arg-type]
        home_team_name=_text(team_links[0]),
        away_team_id=_id_from_href(team_links[1], _TEAM_ID),  # type: ignore[arg-type]
        away_team_name=_text(team_links[1]),
        start_time=_datetime_pl(_text(box.select_one(".game-date"))),
        home_sets=_int(_text(scores[0])),
        away_sets=_int(_text(scores[1])),
        sets=_parse_sets(soup),
        phase=value("Faza"),
        round=_int(round_) if round_ else None,
        match_number=value("Numer meczu"),
        mvp_player_id=_id_from_href(mvp_link, _PLAYER_ID) if mvp_link else None,
        mvp_name=value("MVP"),
        attendance=_int(attendance) if attendance else None,
        referees=[_text(td) for label, td in info.items() if label.startswith("Sędzia")],
        venue=VenueInfo(
            name=venue_name,
            address=value("Adres"),
            city=value("Miasto"),
            capacity=_int(capacity) if capacity else None,
        )
        if venue_name
        else None,
    )


# ------------------------------------------------------------------- team


def parse_team_season(html: bytes | str, tour_id: int, team_id: int) -> TeamSeasonPage:
    soup = _soup(html)
    roster: dict[int, RosterEntry] = {}
    pattern = re.compile(rf"/(?:players|zawodnicy)/id/(\d+)/tour/{tour_id}\b")
    for link in soup.select(_PLAYER_LINKS):
        match = pattern.search(_attr(link, "href"))
        if match is None:
            continue
        player_id = int(match.group(1))
        name = _text(link.select_one("h3")) or None
        entry = RosterEntry(
            player_id=player_id,
            name=name,
            shirt_number=_int(_text(link.select_one("h2"))),
            position_label=_text(link.select_one("h4")) or None,
        )
        # The same player is linked several times; keep the richest link.
        if player_id not in roster or (name and roster[player_id].name is None):
            roster[player_id] = entry
    if not roster:
        # Every team has players; an empty roster means the markup changed
        # (and the crawler would silently discover no players).
        raise ParseError(f"team {team_id}: no players found on the team page")
    return TeamSeasonPage(
        tour_id=tour_id,
        team_id=team_id,
        team_name=_page_title(soup),
        roster=sorted(roster.values(), key=lambda r: r.player_id),
    )


# ----------------------------------------------------------------- player


def _profile_fields(soup: BeautifulSoup) -> dict[str, str]:
    """<div class="number">Label: <span><h3>value</h3></span></div> -> {label: value}."""
    fields: dict[str, str] = {}
    for div in soup.select("div.number"):
        h3 = div.select_one("h3")
        label = next((s.strip() for s in div.strings if s.strip()), "")
        if h3 is not None and label.endswith(":"):
            fields.setdefault(label.removesuffix(":"), _text(h3))
    return fields


def _parse_career(soup: BeautifulSoup) -> list[CareerEntry]:
    for table in soup.select("table"):
        if _header_texts(table)[:2] != ["data od", "do"]:
            continue
        career = []
        for tr in table.select("tbody tr"):
            cells = tr.select(":scope > td")
            if len(cells) < 5:
                continue
            link = cells[4].select_one("a")
            career.append(
                CareerEntry(
                    date_from=_date_pl(_text(cells[0])),
                    date_to=_date_pl(_text(cells[1])),
                    position_label=_text(cells[2]) or None,
                    shirt_number=_int(_text(cells[3])),
                    team_name=_text(cells[4]),
                    team_url=_attr(link, "href") or None if link else None,
                )
            )
        return career
    return []


def _column_int(cells: list[str], index: int) -> int:
    value = _int(cells[index])
    if value is None:
        raise ParseError(f"column {index} ({PLAYER_MATCH_COLUMNS[index]}): {cells[index]!r}")
    return value


def _parse_player_matches(soup: BeautifulSoup) -> list[PlayerMatchRow]:
    for table in soup.select("table"):
        if not table.select("tbody a[href*='/games/id/']"):
            continue
        header_rows = table.select("thead tr")
        if not header_rows or _text(header_rows[-1].select_one("th")) != "Rozegrane mecze":
            continue
        columns = [_text(th) for th in header_rows[-1].select("th")]
        if columns != PLAYER_MATCH_COLUMNS:
            raise ParseError(f"per-match table columns changed: {columns}")
        rows = []
        for tr in table.select("tbody tr"):
            link = tr.select_one("a[href*='/games/id/']")
            if link is None:
                continue  # totals / averages row
            cells = [_text(td) for td in tr.select(":scope > td")]
            if len(cells) != len(PLAYER_MATCH_COLUMNS):
                raise ParseError(f"per-match row has {len(cells)} cells")
            count = partial(_column_int, cells)
            rows.append(
                PlayerMatchRow(
                    match_id=_id_from_href(link, _GAME_ID),  # type: ignore[arg-type]
                    sets_played=count(1),
                    points_total=count(2),
                    break_points=count(3),
                    points_balance=count(4),
                    serve_total=count(5),
                    serve_errors=count(6),
                    serve_aces=count(7),
                    serve_eff_pct=_pct(cells[8]),
                    reception_total=count(9),
                    reception_errors=count(10),
                    reception_positive_pct=_pct(cells[11]),
                    reception_perfect_pct=_pct(cells[12]),
                    attack_total=count(13),
                    attack_errors=count(14),
                    attack_blocked=count(15),
                    attack_kills=count(16),
                    attack_kill_pct=_pct(cells[17]),
                    attack_eff_pct=_pct(cells[18]),
                    block_points=count(19),
                    block_touches=count(20),
                    digs=count(21),
                    assists=count(22),
                )
            )
        return rows
    return []  # older seasons have no per-match table


def parse_player_season(html: bytes | str, tour_id: int, player_id: int) -> PlayerSeasonPage:
    soup = _soup(html)
    fields = _profile_fields(soup)
    team_h2 = next((h for h in soup.find_all("h2") if not h.get("class")), None)
    return PlayerSeasonPage(
        tour_id=tour_id,
        player_id=player_id,
        full_name=_page_title(soup),
        current_team_name=_text(team_h2) or None,
        birth_date=_date_pl(fields.get("Data urodzenia", "")),
        height_cm=_int(fields.get("Wzrost", "")),
        weight_kg=_int(fields.get("Waga", "")),
        spike_reach_cm=_int(fields.get("Zasięg z wyskoku do ataku", "")),
        position_label=fields.get("Pozycja") or None,
        career=_parse_career(soup),
        matches=_parse_player_matches(soup),
    )
