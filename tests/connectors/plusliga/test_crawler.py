"""End-to-end tests: crawler -> Bronze -> validation, against a fake site."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from tests.connectors.plusliga.fake_site import AFTER_SEASON, SEASON, TOUR, FakeSite
from vbdata.connectors.plusliga import urls
from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
from vbdata.connectors.plusliga.validate import validate_season
from vbdata.identity import mint_id
from vbdata.ingestion.bronze import BronzeStore
from vbdata.ingestion.http import PoliteHttpClient


@pytest.fixture
def site() -> FakeSite:
    return FakeSite()


def crawl(
    site: FakeSite, root: Path, now: datetime = AFTER_SEASON, full_refresh: bool = False
) -> tuple[PlusLigaCrawler, PoliteHttpClient]:
    client = PoliteHttpClient(
        "test", min_interval_s=0, transport=httpx.MockTransport(site.handler), sleep=lambda _: None
    )
    crawler = PlusLigaCrawler(client, BronzeStore(root), full_refresh=full_refresh, now=lambda: now)
    return crawler, client


def snapshot_files(root: Path) -> list[Path]:
    return sorted(root.glob("source=plusliga/**/*.html"))


def test_first_run_ingests_whole_season(site: FakeSite, tmp_path: Path) -> None:
    crawler, _ = crawl(site, tmp_path)
    manifest = crawler.ingest_season(SEASON)

    assert manifest.status == "succeeded"
    assert manifest.counts["schedule.new"] == 1
    assert manifest.counts["match.new"] == 2  # 1003 has not started
    assert manifest.counts["matches_not_started"] == 1
    assert manifest.counts["team_season.new"] == 2
    assert manifest.counts["player_season.new"] == 4
    assert manifest.http_requests == 9
    assert len(snapshot_files(tmp_path)) == 9
    assert list((tmp_path / "_runs" / "source=plusliga").glob("*.json"))


def test_rerun_is_idempotent_and_cheap(site: FakeSite, tmp_path: Path) -> None:
    crawl(site, tmp_path)[0].ingest_season(SEASON)
    before = snapshot_files(tmp_path)

    site.widget_game = 9001  # raw HTML changes, season content does not
    manifest = crawl(site, tmp_path, now=AFTER_SEASON + timedelta(hours=1))[0].ingest_season(SEASON)

    assert manifest.status == "succeeded"
    assert manifest.http_requests == 1  # only the schedule page
    assert manifest.counts["schedule.unchanged"] == 1
    assert manifest.counts["match.skipped"] == 2
    assert snapshot_files(tmp_path) == before  # no duplicate snapshots


def test_full_refresh_refetches_but_writes_nothing_new(site: FakeSite, tmp_path: Path) -> None:
    crawl(site, tmp_path)[0].ingest_season(SEASON)
    before = snapshot_files(tmp_path)
    manifest = crawl(site, tmp_path, full_refresh=True)[0].ingest_season(SEASON)
    assert manifest.http_requests == 9
    assert manifest.counts["player_season.unchanged"] == 4
    assert snapshot_files(tmp_path) == before


def test_changed_content_creates_new_snapshot(site: FakeSite, tmp_path: Path) -> None:
    crawl(site, tmp_path)[0].ingest_season(SEASON)
    site.points[(1001, 101)] = 41  # the provider corrects a statistic
    manifest = crawl(site, tmp_path, full_refresh=True)[0].ingest_season(SEASON)
    assert manifest.counts["player_season.changed"] == 1
    record = tmp_path / "source=plusliga/entity=player_season" / f"record_id={TOUR}-101"
    assert len(list(record.glob("*.html"))) == 2  # old snapshot kept for audit


def test_failures_are_recorded_and_retried_next_run(site: FakeSite, tmp_path: Path) -> None:
    failing_url = urls.player_season_url(TOUR, 202)
    site.failing.add(failing_url)
    manifest = crawl(site, tmp_path)[0].ingest_season(SEASON)
    assert manifest.status == "partial"
    assert [f.url for f in manifest.failures] == [failing_url]

    site.failing.clear()
    manifest = crawl(site, tmp_path)[0].ingest_season(SEASON)
    assert manifest.status == "succeeded"
    assert manifest.http_requests == 2  # schedule + the previously failed page
    assert manifest.counts["player_season.new"] == 1


def test_recent_matches_are_refetched(site: FakeSite, tmp_path: Path) -> None:
    during_season = datetime(2024, 9, 21, tzinfo=UTC)
    crawl(site, tmp_path, now=during_season)[0].ingest_season(SEASON)
    manifest = crawl(site, tmp_path, now=during_season + timedelta(days=1))[0].ingest_season(SEASON)
    # 1002 (20 Sep) is still inside its 7-day correction window: re-fetched.
    # 1001 (13 Sep) was last fetched after its window closed (20 Sep): final.
    assert manifest.counts["match.unchanged"] == 1
    assert manifest.counts["match.skipped"] == 1


def test_unparseable_page_is_stored_and_reported(site: FakeSite, tmp_path: Path) -> None:
    broken = urls.match_url(1002)
    original = site.pages

    def pages_with_broken_match() -> dict[str, str]:
        result = original()
        result[broken] = "<html><body>maintenance</body></html>"
        return result

    site.pages = pages_with_broken_match  # type: ignore[method-assign]
    manifest = crawl(site, tmp_path)[0].ingest_season(SEASON)
    assert manifest.status == "partial"
    assert manifest.counts["match.parse_failed"] == 1
    latest = BronzeStore(tmp_path).latest("plusliga", "match", "1002")
    assert latest is not None
    assert latest.meta.ingestion_status == "parse_failed"


def test_missing_schedule_fails_the_run(site: FakeSite, tmp_path: Path) -> None:
    site.failing.add(urls.schedule_url(TOUR))
    crawler, _ = crawl(site, tmp_path)
    with pytest.raises(RuntimeError, match="schedule"):
        crawler.ingest_season(SEASON)
    manifest_files = list((tmp_path / "_runs" / "source=plusliga").glob("*.json"))
    assert len(manifest_files) == 1
    assert '"status": "failed"' in manifest_files[0].read_text()


# ------------------------------------------------------------- validation


def test_validate_season_reconciles_points(site: FakeSite, tmp_path: Path) -> None:
    crawl(site, tmp_path)[0].ingest_season(SEASON)
    report = validate_season(BronzeStore(tmp_path), SEASON)

    assert report.ok, report.errors
    assert report.build.count("matches") == 2
    assert report.build.count("player_match_stats") == 8
    # Match 1001: Alpha 75 points = 60 player points + Beta's 6 errors + 9 other.
    rec = {(r.source_match_id, r.team_id): r for r in report.reconciliation}
    assert rec[(1001, mint_id("team", "plusliga", 10))].unexplained == 9
    assert rec[(1001, mint_id("team", "plusliga", 20))].unexplained == 60 - 50 - 6


def test_validate_flags_impossible_points(site: FakeSite, tmp_path: Path) -> None:
    site.points[(1001, 201)] = 80  # more points than Beta scored
    crawl(site, tmp_path)[0].ingest_season(SEASON)
    report = validate_season(BronzeStore(tmp_path), SEASON)
    assert not report.ok
    assert any("exceed team points" in e for e in report.errors)


def test_validate_without_data(tmp_path: Path) -> None:
    report = validate_season(BronzeStore(tmp_path), SEASON)
    assert not report.ok
