"""Builders for synthetic PlusLiga pages.

They reproduce the HTML structure of the real site (as of 2026-12) with
fictional teams and players, so tests do not redistribute PLS content.
"""

from __future__ import annotations

from dataclasses import dataclass, field


def _page(body: str) -> str:
    return f"<html><head><title>t</title></head><body>{body}</body></html>"


# ---------------------------------------------------------------- schedule


@dataclass
class Game:
    match_id: int
    team_a: tuple[int, str]
    team_b: tuple[int, str]
    when: str = "13.09.2024, 20:30"
    sets: tuple[int, int] | None = (3, 0)
    phase: str = "RS"
    golden: tuple[int, int] | None = None


def _game_section(game: Game, widget: bool = False) -> str:
    a = "···" if game.sets is None else str(game.sets[0])
    b = "···" if game.sets is None else str(game.sets[1])
    team_attr = "" if widget else f' data-team="{game.team_a[0]},{game.team_b[0]}"'
    golden = ""
    if game.golden:
        golden = (
            '<div class="game-result notranslate goldset">'
            f'<span class="game-score win">{game.golden[0]}</span>'
            f'<span class="game-score lost">{game.golden[1]}</span></div>'
        )
    return f"""
<section class="filterable-content filterable-content-{game.phase} ajax-synced-games"
  data-game-id="{game.match_id}" data-game-source="g"{team_attr}>
 <div class="game-box">
  <div class="game-date"><span>{game.when}</span><span class="game-stage">Faza X</span></div>
  <div class="notranslate game-team left">{game.team_a[1]}</div>
  <div class="game-result-box"><div class="game-result notranslate">
   <span class="game-score" data-synced-games-content="setsTeamA">{a}</span>
   <span class="doubledot">:</span>
   <span class="game-score" data-synced-games-content="setsTeamB">{b}</span>
  </div>{golden}</div>
  <div class="notranslate game-team right">{game.team_b[1]}</div>
  <div class="game-more"><a href="/games/action/show/id/{game.match_id}/tour/47/nocookies/1.html">Więcej</a></div>
 </div>
</section>"""


def schedule_page(games: list[Game], widget_games: list[Game] | None = None) -> str:
    widget = "".join(_game_section(g, widget=True) for g in widget_games or [])
    season = "".join(_game_section(g) for g in games)
    return _page(f'<div class="widget">{widget}</div><div class="games">{season}</div>')


# ------------------------------------------------------------------- match


@dataclass
class MatchInfo:
    match_id: int
    home: tuple[int, str]
    away: tuple[int, str]
    when: str = "13.09.2024, 20:30"
    sets: list[tuple[int, int]] = field(default_factory=lambda: [(25, 20)] * 3)
    durations: list[str] | None = None
    phase: str = "Zasadnicza"
    round: str = "1"
    mvp: tuple[int, str] | None = (101, "Jan Alfa")
    attendance: str | None = "1500"
    venue: str | None = "Hala Testowa"


def match_page(info: MatchInfo) -> str:
    home_sets = sum(1 for h, a in info.sets if h > a)
    away_sets = len(info.sets) - home_sets
    played = bool(info.sets)
    rows = ""
    running = [0, 0]
    for i, (h, a) in enumerate(info.sets, start=1):
        running[0 if h > a else 1] += 1
        duration = info.durations[i - 1] if info.durations else "0:25"
        rows += f"""<tr><td class="big"><span class="number">{i}</span></td>
          <td><span class="number">{duration}</span></td>
          <td><span class="number">{h}</span><span class="number">:</span><span class="number">{a}</span></td>
          <td><span>{running[0]}</span><span>:</span><span>{running[1]}</span></td></tr>"""
    sets_table = (
        f"""<table class="rank-table"><thead><tr><th>Set</th><th>Czas</th><th>Punkty</th>
        <th>Wynik</th></tr></thead><tbody>{rows}</tbody></table>"""
        if played
        else ""
    )
    mvp = (
        f'<tr><th>MVP:</th><td><span class="name"><a href="/players/id/{info.mvp[0]}/tour/47.html">'
        f"{info.mvp[1]}</a></span></td></tr>"
        if info.mvp
        else ""
    )
    attendance = (
        f"<tr><th>Liczba widzów:</th><td><span>{info.attendance}</span></td></tr>"
        if info.attendance
        else ""
    )
    venue = (
        f"""<table><tbody><tr><th>Nazwa:</th><td>{info.venue}</td></tr>
        <tr><th>Adres:</th><td>ul. Testowa 1</td></tr><tr><th>Miasto:</th><td>Testowo</td></tr>
        <tr><th>Liczba miejsc siedzących w hali:</th><td>3000</td></tr></tbody></table>"""
        if info.venue
        else ""
    )
    score_a = str(home_sets) if played else "···"
    score_b = str(away_sets) if played else "···"
    return _page(f"""
<h1 class="title">Mecze</h1>
<div class="game-box game-box-big complete">
 <div class="notranslate game-team left"><a href="/teams/id/{info.home[0]}/tour/47.html">{info.home[1]}</a></div>
 <div class="game-result-box"><div class="game-result-date"><div class="game-result notranslate">
  <span class="game-score" data-synced-games-content="setsTeamA">{score_a}</span>
  <span class="doubledot">:</span>
  <span class="game-score" data-synced-games-content="setsTeamB">{score_b}</span>
 </div><div class="game-date">{info.when}</div></div></div>
 <div class="notranslate game-team right"><a href="/teams/id/{info.away[0]}/tour/47.html">{info.away[1]}</a></div>
</div>
{sets_table}
<table><tbody>
 <tr><th>Faza:</th><td><span class="name">{info.phase}</span></td></tr>
 <tr><th>Termin:</th><td><span class="name">{info.round}</span></td></tr>
 <tr><th>Numer meczu:</th><td><span class="name">001</span></td></tr>
 {mvp}{attendance}
</tbody></table>
<table><tbody><tr><th>Sędzia pierwszy:</th><td>Anna Sędzia</td></tr>
 <tr><th>Sędzia drugi:</th><td>Piotr Sędzia</td></tr></tbody></table>
{venue}""")


# -------------------------------------------------------------------- team


def team_page(
    tour_id: int,
    name: str,
    players: list[tuple[int, str, int, str]],
    player_path: str = "players",
) -> str:
    """``player_path``: "players" (men's sites) or "zawodnicy" (women's site)."""
    cards = "".join(
        f"""<div><a href="/{player_path}/id/{pid}/tour/{tour_id}.html"><img alt="{pname}"/>
        <h2>{number}</h2><div><h3 class="notranslate">{pname}</h3><h4>{position}</h4></div></a>
        <a href="/players/id/{pid}/tour/{tour_id}.html">{pname}</a></div>"""
        for pid, pname, number, position in players
    )
    # A link to the same player in another season must be ignored.
    other = '<a href="/players/id/999/tour/1.html">Old player</a>'
    return _page(f'<h1 class="title">Kluby</h1><h1>{name}</h1>{cards}{other}')


# ------------------------------------------------------------------ player

HEADER = (
    "<tr><th>Rozegrane mecze</th><th>Sety</th><th>Suma</th><th>BP</th><th>Bilans</th>"
    "<th>Suma</th><th>Błąd</th><th>As</th><th>Eff%</th>"
    "<th>Suma</th><th>Błąd</th><th>Poz%</th><th>Perf%</th>"
    "<th>Suma</th><th>Błąd</th><th>Blok</th><th>Pkt</th><th>Skut%</th><th>Eff%</th>"
    "<th>Pkt</th><th>Wyblok</th><th>Obrona</th><th>Asysta</th></tr>"
)


@dataclass
class StatsRow:
    match_id: int
    points: int = 10
    serve_errors: int = 2
    attack_errors: int = 1
    sets: int = 3
    reception: tuple[int, str, str] = (10, "60%", "30%")  # total, Poz%, Perf%


def _stats_row(row: StatsRow) -> str:
    rec_total, poz, perf = row.reception
    cells = [
        str(row.sets), str(row.points), "3", "+5",
        "12", str(row.serve_errors), "1", "-8%",
        str(rec_total), "1", poz, perf,
        "20", str(row.attack_errors), "1", "9", "45%", "35%",
        "1", "2", "4", "0",
    ]  # fmt: skip
    tds = "".join(f"<td>{c}</td>" for c in cells)
    return (
        f'<tr class="notranslate"><td><a href="/games/id/{row.match_id}.html">A -<br/>B</a></td>'
        f"{tds}</tr>"
    )


def player_page(
    full_name: str,
    team: str,
    rows: list[StatsRow],
    header: str = HEADER,
    team_id: int = 10,
    height: int = 198,
    career: list[tuple[int, str, str, str]] | None = None,
    birth: str = "03.06.2000",
    site: str = "https://www.tauronliga.pl",
    tour: int = 47,
) -> str:
    """``career``: (team_id, team_name, date_from, date_to) stints in season
    ``tour`` on ``site``; defaults to one stint at ``team_id`` for the season."""
    profile = f"""<div class="row">
     <div class="number">Data urodzenia: <span><h3>{birth}</h3></span></div>
     <div class="number">Pozycja: <span><h3>Przyjmujący</h3></span></div>
     <div class="number">Wzrost: <span><h3>{height}</h3></span></div>
     <div class="number">Waga: <span><h3>86</h3></span></div>
     <div class="number">Zasięg z wyskoku do ataku: <span><h3>350</h3></span></div></div>"""
    stints = career or [(team_id, team, "11.09.2024", "30.05.2025")]
    career_rows = "".join(
        f"""<tr><td><small>{start}</small></td><td><small>{end}</small></td>
      <td><small>Przyjmujący</small></td><td>7</td>
      <td><a href="{site}/teams/id/{tid}/tour/{tour}.html">{name}</a></td></tr>"""
        for tid, name, start, end in stints
    )
    # A stint in another league whose tour ID collides with ours must be ignored.
    other = "https://www.tauron1liga.pl" if "tauronliga.pl" in site else "https://www.tauronliga.pl"
    career_rows += f"""<tr><td><small>01.09.2020</small></td><td><small>31.05.2021</small></td>
      <td><small>Libero</small></td><td>9</td>
      <td><a href="{other}/teams/id/20/tour/{tour}.html">Other league</a></td></tr>"""
    career_table = f"""<table><thead><tr><th>data od</th><th>do</th><th>Pozycja</th><th>Numer</th>
      <th>Drużyna</th></tr></thead><tbody>{career_rows}</tbody></table>"""
    records = """<table><tbody><tr><td></td><td>Najwyższa liczba punktów</td><td>20</td>
      <td><a href="/games/id/1.html">vs</a></td></tr></tbody></table>"""
    body_rows = "".join(_stats_row(r) for r in rows)
    matches = (
        f"""<table class="rs-standings-table"><thead><tr><th></th><th></th>
      <th colspan="3">Punkty</th></tr>{header}</thead><tbody>{body_rows}
      <tr><td>Łącznie ({len(rows)})</td></tr></tbody></table>"""
        if rows
        else ""
    )
    return _page(
        f'<h1 class="title">Zawodnicy</h1><h1>{full_name}</h1><h2>{team}</h2>'
        f'<h2 class="title">KARIERA</h2>{profile}{career_table}{records}{matches}'
    )
