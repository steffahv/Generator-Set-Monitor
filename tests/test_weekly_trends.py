from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main


def test_root_index_avoids_browser_cache():
    client = TestClient(main.app)
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "no-store, no-cache, must-revalidate, max-age=0"
    assert response.headers.get("Pragma") == "no-cache"
    assert response.headers.get("Expires") == "0"


@pytest.mark.parametrize("metric", ["running_hours", "num_starts"])
@pytest.mark.parametrize("reference", [None, date(2026, 10, 30)])
def test_weekly_wow_uses_reference_weekday_despite_weekend_captures(monkeypatch, metric, reference):
    # Friday pairs are complete. Saturday is partial and Sunday has no readings.
    readings = {
        "2026-10-16": 100.0,
        "2026-10-18": 110.0,
        "2026-10-23": 150.0,
        "2026-10-24": 155.0,
        "2026-10-25": None,
        "2026-10-30": 170.0,
    }
    records = [
        (1, 1, "Test site", "Ancash", "generator", 1, day, value)
        for day, value in readings.items()
    ]
    monkeypatch.setattr(main, "get_cached_analytics_history", lambda *args: records)

    class EmptyResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeDB:
        def execute(self, *args):
            return EmptyResult()

    result = main.generator_trends(
        metric=metric, granularity="week", reference_date=reference, db=FakeDB()
    )
    region = next(item for item in result["sites"] if item["name"] == "Ancash")
    week43 = result["labels"].index("Week 43 (2026)")
    week44 = result["labels"].index("Week 44 (2026)")
    assert region["values"][week43] == 50.0
    assert region["values"][week44] == 20.0
    assert result["total"][week43] == 50.0
    assert result["site_values"][0]["value"] == 20.0


def test_weekly_accumulation_resets_by_calendar_month(monkeypatch):
    readings = {
        "2026-10-09": 90.0,
        "2026-10-16": 100.0,
        "2026-10-23": 110.0,
        "2026-10-30": 130.0,
        "2026-11-06": 160.0,
        "2026-11-13": 200.0,
    }
    records = [
        (1, 1, "Test site", "San Martin", "generator", 1, day, value)
        for day, value in readings.items()
    ]
    monkeypatch.setattr(main, "get_cached_analytics_history", lambda *args: records)

    class EmptyResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeDB:
        def execute(self, *args):
            return EmptyResult()

    result = main.generator_trends(
        metric="running_hours",
        granularity="week",
        reference_date=date(2026, 11, 13),
        db=FakeDB(),
    )
    san_martin = next(item for item in result["regional_accumulated"] if item["name"] == "San Martin")

    # San Martin avoids the published Week 42 Ancash override. Week 42 is a
    # legacy (pre-cutover) week read via SQL, which FakeDB leaves empty.
    assert result["labels"] == [
        "Week 42 (2026)",
        "Week 43 (2026)",
        "Week 44 (2026)",
        "Week 45 (2026)",
        "Week 46 (2026)",
    ]
    assert san_martin["values"] == [0.0, 10.0, 30.0, 30.0, 70.0]
    # The GE total also carries the fixed Week 42 Ancash value (132.5) through
    # October, then resets with Week 45 (Monday Nov 2).
    assert result["accumulated"] == [132.5, 142.5, 162.5, 30.0, 70.0]


def test_monthly_trend_uses_calendar_month_boundary_not_cross_month_week(monkeypatch):
    readings = {
        "2026-09-30": 90.0,
        "2026-10-23": 100.0,
        "2026-10-30": 110.0,
        "2026-10-31": 112.0,
        "2026-11-01": 113.0,
        "2026-11-06": 160.0,
    }
    records = [
        (1, 1, "Test site", "Ancash", "generator", 1, day, value)
        for day, value in readings.items()
    ]
    monkeypatch.setattr(main, "get_cached_analytics_history", lambda *args: records)

    class EmptyResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeDB:
        def execute(self, *args):
            return EmptyResult()

    result = main.generator_trends(
        metric="running_hours",
        granularity="month",
        reference_date=date(2026, 11, 6),
        db=FakeDB(),
    )
    region = next(item for item in result["sites"] if item["name"] == "Ancash")
    october = result["labels"].index("Oct-26")
    november = result["labels"].index("Nov-26")

    assert region["values"][october] == 22.0
    assert region["values"][november] == 48.0
    assert result["total"][november] == 48.0
