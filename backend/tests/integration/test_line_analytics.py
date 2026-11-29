"""Line quality, service coverage, and attribute distribution tests."""

from datetime import time
from decimal import Decimal

from app.main import app
from app.services.line_analytics import LineAnalyticsService


class _MultiBatchSession:
    def __init__(self, batches: list[list[tuple[object, ...]]]) -> None:
        self.batches = list(batches)
        self.statements: list[object] = []

    def execute(self, statement: object) -> list[tuple[object, ...]]:
        self.statements.append(statement)
        return self.batches.pop(0) if self.batches else []


def test_line_quality_handles_normal_loop_short_and_polyline_fallback() -> None:
    # Line 1: normal bus with amap distance 10km, ~5.56km straight -> ratio ~1.80, 3 stops -> avg spacing 5000m
    # Line 2: loop line (excluded from non-linear ratio)
    # Line 3: missing distance_km -> fallback to polyline points (~2.22km), straight < 0.5km? Let's make straight ~2.22km
    # Line 4: very short straight distance (<0.5km) -> excluded from non-linear ratio
    lines_batch = [
        (1, "1路", "1路(A--B)", "普通公交", "A", "B", False, Decimal("10.000")),
        (2, "2路", "2路(环线)", "普通公交", "C", "C", True, Decimal("8.000")),
        (3, "3路", "3路(D--E)", "普通公交", "D", "E", False, None),
        (4, "4路", "4路(F--G)", "普通公交", "F", "G", False, Decimal("1.000")),
    ]
    stops_batch = [
        (1, 1, Decimal("121.50"), Decimal("31.20")),
        (1, 2, Decimal("121.50"), Decimal("31.225")),
        (1, 3, Decimal("121.50"), Decimal("31.25")),
        (2, 1, Decimal("121.50"), Decimal("31.20")),
        (2, 2, Decimal("121.50"), Decimal("31.21")),
        (3, 1, Decimal("121.50"), Decimal("31.20")),
        (3, 2, Decimal("121.50"), Decimal("31.22")),
        (4, 1, Decimal("121.50"), Decimal("31.20")),
        (4, 2, Decimal("121.50"), Decimal("31.201")),  # ~111m < 0.5km
    ]
    fallback_paths_batch = [
        (3, 1, Decimal("121.50"), Decimal("31.20")),
        (3, 2, Decimal("121.50"), Decimal("31.21")),
        (3, 3, Decimal("121.50"), Decimal("31.22")),
    ]
    session = _MultiBatchSession([lines_batch, stops_batch, fallback_paths_batch])

    res = LineAnalyticsService(session).line_quality(amap_type="普通公交", limit=10)  # type: ignore[arg-type]

    assert res.total_lines == 4
    assert res.valid_ratio_lines == 2
    assert res.excluded_loop_lines == 1
    assert res.excluded_short_or_incomplete_lines == 1
    assert res.high_detour_line_count == 1  # Line 1 ratio ~1.80 > 1.4
    assert res.high_detour_share == 0.5
    assert res.valid_spacing_lines == 4
    # Line 1 comes first (highest non-linear ratio); Lines 2 & 4 (None) sort last
    assert res.items[0].line_id == 1
    assert res.items[0].non_linear_ratio is not None and res.items[0].non_linear_ratio > 1.7
    assert res.items[0].avg_stop_spacing_m == 5000.0
    line3 = next(i for i in res.items if i.line_id == 3)
    assert line3.distance_source == "polyline"
    assert 2.20 <= line3.distance_km <= 2.25
    assert [i.line_id for i in res.items[-2:]] == [2, 4]


def test_service_coverage_counts_valid_missing_overnight_and_stops() -> None:
    lines_batch = [
        (1, time(6, 0), time(21, 0)),
        (2, time(23, 30), time(4, 30)),
        (3, None, None),
    ]
    stops_batch = [
        (1, 101),
        (1, 102),
        (2, 102),
        (2, 103),
    ]
    session = _MultiBatchSession([lines_batch, stops_batch])

    res = LineAnalyticsService(session).service_coverage(amap_type="普通公交")  # type: ignore[arg-type]

    assert res.total_lines == 3
    assert res.valid_time_lines == 2
    assert res.missing_time_lines == 1
    assert res.overnight_lines == 1
    assert res.night_covered_lines == 1  # only line 2 operates in 22..4
    assert len(res.items) == 24
    assert res.items[10].operating_line_count == 1
    assert res.items[10].covered_stop_count == 2
    assert res.items[23].operating_line_count == 1
    assert res.items[23].covered_stop_count == 2
    assert res.items[1].operating_line_count == 1


def test_line_attributes_aggregates_types_companies_fares_and_distances() -> None:
    available_types_batch = [("普通公交", 3), ("地铁", 1)]
    rows_batch = [
        ("普通公交", "公司A", Decimal("2.00"), Decimal("2.00"), Decimal("4.000"), False),
        ("普通公交", "公司A", Decimal("3.00"), Decimal("7.00"), Decimal("12.000"), False),
        ("普通公交", None, Decimal("0.00"), Decimal("0.00"), Decimal("26.000"), True),
        ("普通公交", "公司B", Decimal("5.00"), Decimal("5.00"), None, None),
    ]
    session = _MultiBatchSession([available_types_batch, rows_batch])

    res = LineAnalyticsService(session).line_attributes(amap_type="普通公交")  # type: ignore[arg-type]

    assert res.available_types == ["普通公交", "地铁"]
    assert res.total_lines == 4
    fare_map = {item.label: item.count for item in res.by_fare_mode}
    assert fare_map["单一票价 ≤2元"] == 1
    assert fare_map["单一票价 >2元"] == 1
    assert fare_map["分段计价"] == 1
    assert fare_map["未标注/免费(0元)"] == 1

    dist_map = {item.label: item.count for item in res.by_distance_bucket}
    assert dist_map["< 5km"] == 1
    assert dist_map["10 - 15km"] == 1
    assert dist_map["> 25km"] == 1
    assert dist_map["缺失"] == 1

    company_map = {item.label: item.count for item in res.by_company}
    assert company_map == {"公司A": 2, "公司B": 1, "未标注": 1}

    loop_map = {item.label: item.count for item in res.by_loop_flag}
    assert loop_map == {"常规线路": 2, "环线": 1, "未标注": 1}


def test_openapi_registers_line_quality_routes() -> None:
    paths = app.openapi()["paths"]
    assert "/api/analytics/lines/quality" in paths
    assert "/api/analytics/lines/service-coverage" in paths
    assert "/api/analytics/lines/attributes" in paths
