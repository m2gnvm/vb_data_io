"""Season crawler: schedule -> matches -> team rosters -> player pages (ADR-004).

Refresh policy (keeps re-runs cheap and polite):

* The schedule page is fetched on every run (1 request).
* A match page is fetched if there is no usable snapshot, or the latest
  snapshot was taken less than ``refresh_window`` after the match started
  (statistics can still be corrected). Matches that have not started yet
  are skipped.
* Team and player pages are fetched if there is no usable snapshot, or the
  latest snapshot is older than the season's last started match plus
  ``refresh_window``.
* ``full_refresh=True`` fetches everything.
* A team or player page that does not exist (HTTP 404) is counted as
  ``<entity>.not_found`` and does not fail the run (``MAY_BE_MISSING``).

A snapshot is written only when the parsed content changed (see bronze.py).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TypeVar

import structlog
from pydantic import BaseModel

from vbdata.connectors.plusliga import urls
from vbdata.connectors.plusliga.parsers import (
    ParseError,
    parse_match,
    parse_player_season,
    parse_schedule,
    parse_team_season,
)
from vbdata.connectors.plusliga.schemas import SCHEMA_VERSION, SchedulePage, TeamSeasonPage
from vbdata.ingestion.bronze import (
    BronzeStore,
    RunFailure,
    RunManifest,
    SnapshotMeta,
    sha256_hex,
)
from vbdata.ingestion.http import FetchError, PoliteHttpClient

log = structlog.get_logger(__name__)

M = TypeVar("M", bound=BaseModel)


# Pages the source may legitimately not have (HTTP 404 is recorded, not failed).
# Schedule and match pages must exist: a 404 there is still a failure.
MAY_BE_MISSING = frozenset({"team_season", "player_season"})


def new_run_id(now: datetime) -> str:
    return f"{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"


class PlusLigaCrawler:
    def __init__(
        self,
        client: PoliteHttpClient,
        store: BronzeStore,
        refresh_window: timedelta = timedelta(days=7),
        full_refresh: bool = False,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        league: urls.League = urls.PLUSLIGA,
    ) -> None:
        self.client = client
        self.store = store
        self.refresh_window = refresh_window
        self.full_refresh = full_refresh
        self.now = now
        self.league = league
        self.source_name = league.key

    # ------------------------------------------------------------ public

    def ingest_season(self, season: urls.SeasonRef, run_id: str | None = None) -> RunManifest:
        started = self.now()
        manifest = RunManifest(
            run_id=run_id or new_run_id(started),
            source_name=self.source_name,
            params={
                "season": season.label,
                "tour_id": str(season.tour_id),
                "full_refresh": str(self.full_refresh),
                "refresh_window_days": str(self.refresh_window.days),
            },
            started_at=started,
        )
        structlog.contextvars.bind_contextvars(ingestion_run_id=manifest.run_id)
        log.info("run_started", season=season.label, tour_id=season.tour_id)
        requests_before = self.client.request_count
        try:
            self._crawl(season, manifest)
            manifest.status = "partial" if manifest.failures else "succeeded"
        except Exception as exc:
            manifest.status = "failed"
            log.exception("run_failed", error=str(exc))
            raise
        finally:
            manifest.finished_at = self.now()
            manifest.http_requests = self.client.request_count - requests_before
            path = self.store.write_manifest(manifest)
            log.info(
                "run_finished",
                status=manifest.status,
                counts=manifest.counts,
                failures=len(manifest.failures),
                http_requests=manifest.http_requests,
                manifest=str(path),
            )
            structlog.contextvars.unbind_contextvars("ingestion_run_id")
        return manifest

    # ----------------------------------------------------------- crawling

    def _crawl(self, season: urls.SeasonRef, manifest: RunManifest) -> None:
        tour = season.tour_id
        schedule = self._ingest(
            manifest,
            entity="schedule",
            record_id=str(tour),
            url=urls.schedule_url(tour, self.league.base_url),
            parse=partial(parse_schedule, tour_id=tour),
            needs_fetch=True,
        )
        if not isinstance(schedule, SchedulePage):
            raise RuntimeError("schedule page could not be ingested; aborting season")

        now = self.now()
        started = [e for e in schedule.entries if e.earliest_start <= now]
        manifest.count("matches_in_schedule", len(schedule.entries))
        manifest.count("matches_not_started", len(schedule.entries) - len(started))

        for entry in started:
            record_id = str(entry.match_id)
            self._ingest(
                manifest,
                entity="match",
                record_id=record_id,
                url=urls.match_url(entry.match_id, self.league.base_url),
                parse=partial(parse_match, match_id=entry.match_id),
                needs_fetch=self._needs_fetch("match", record_id, entry.earliest_start),
            )

        if not started:
            return
        season_cutoff = max(e.earliest_start for e in started)

        team_ids = sorted({tid for e in schedule.entries for tid in e.team_ids})
        player_ids: set[int] = set()
        for team_id in team_ids:
            record_id = f"{tour}-{team_id}"
            team = self._ingest(
                manifest,
                entity="team_season",
                record_id=record_id,
                url=urls.team_season_url(tour, team_id, self.league.base_url),
                parse=partial(parse_team_season, tour_id=tour, team_id=team_id),
                needs_fetch=self._needs_fetch("team_season", record_id, season_cutoff),
            )
            if isinstance(team, TeamSeasonPage):
                player_ids.update(r.player_id for r in team.roster)

        manifest.count("players_discovered", len(player_ids))
        for player_id in sorted(player_ids):
            record_id = f"{tour}-{player_id}"
            self._ingest(
                manifest,
                entity="player_season",
                record_id=record_id,
                url=urls.player_season_url(tour, player_id, self.league.base_url),
                parse=partial(parse_player_season, tour_id=tour, player_id=player_id),
                needs_fetch=self._needs_fetch("player_season", record_id, season_cutoff),
            )

    def _needs_fetch(self, entity: str, record_id: str, changes_until: datetime) -> bool:
        """True if the record may have changed since its latest good snapshot."""
        if self.full_refresh:
            return True
        latest = self.store.latest(self.source_name, entity, record_id)
        if latest is None or latest.meta.ingestion_status != "parsed":
            return True
        return latest.meta.retrieved_at < changes_until + self.refresh_window

    def _ingest(
        self,
        manifest: RunManifest,
        entity: str,
        record_id: str,
        url: str,
        parse: Callable[[bytes], M],
        needs_fetch: bool,
    ) -> M | None:
        """Fetch -> parse -> write snapshot if changed. Returns the parsed record
        (from the network, or from the latest Bronze snapshot when skipped)."""
        latest = self.store.latest(self.source_name, entity, record_id)
        if not needs_fetch and latest is not None:
            manifest.count(f"{entity}.skipped")
            try:
                return parse(latest.read_bytes())
            except ParseError:
                needs_fetch = True  # parser changed or snapshot bad: refetch

        try:
            result = self.client.get(url)
        except FetchError as exc:
            if exc.status_code == 404 and entity in MAY_BE_MISSING:
                # PLS has no page for some team/player seasons (e.g. PlusLiga
                # 2021/22 MKS Będzin). Retrying never helps, so this is not a
                # failure; the team's name comes from the schedule instead.
                manifest.count(f"{entity}.not_found")
                log.warning("page_not_found", entity=entity, record_id=record_id, url=url)
                return None
            manifest.count(f"{entity}.fetch_failed")
            manifest.failures.append(
                RunFailure(entity_type=entity, source_record_id=record_id, url=url, error=str(exc))
            )
            log.warning("fetch_failed", entity=entity, record_id=record_id, error=str(exc))
            return None

        parsed: M | None = None
        parse_error: str | None = None
        try:
            parsed = parse(result.content)
        except ParseError as exc:
            parse_error = str(exc)

        checksum = sha256_hex(result.content)
        fingerprint = (
            sha256_hex(parsed.model_dump_json().encode()) if parsed is not None else checksum
        )
        if latest is not None and latest.meta.content_fingerprint == fingerprint:
            manifest.count(f"{entity}.unchanged")
            log.debug("snapshot_unchanged", entity=entity, record_id=record_id)
            return parsed

        meta = SnapshotMeta(
            source_name=self.source_name,
            entity_type=entity,
            source_record_id=record_id,
            source_url=url,
            final_url=result.final_url,
            retrieved_at=self.now(),
            ingestion_run_id=manifest.run_id,
            http_status=result.status_code,
            content_type=result.content_type,
            payload_checksum=checksum,
            content_fingerprint=fingerprint,
            schema_version=SCHEMA_VERSION,
            ingestion_status="parsed" if parsed is not None else "parse_failed",
            parse_error=parse_error,
        )
        self.store.write(meta, result.content, extension="html")
        if parsed is None:
            manifest.count(f"{entity}.parse_failed")
            manifest.failures.append(
                RunFailure(
                    entity_type=entity,
                    source_record_id=record_id,
                    url=url,
                    error=f"parse error: {parse_error}",
                )
            )
            log.warning("parse_failed", entity=entity, record_id=record_id, error=parse_error)
        else:
            manifest.count(f"{entity}.{'changed' if latest else 'new'}")
            log.info("snapshot_written", entity=entity, record_id=record_id)
        return parsed
