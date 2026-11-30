"""Line quality, service coverage, and attribute distribution tests (grouped by physical line)."""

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


def test_line_quality_groups_directions_into_physical_lines_with_complete_subtables() -> None:
    # Line 1 & 10: two directions of 1路 (021::1路), kept together even when limit=2
    # Line 2: loop line (2路) excluded from non-linear ratio
    # Line 3: missing distance_km -> fallback to polyline points
    # Line 4: very short straight distance (<0.5km) -> excluded from non-linear ratio
    lines_batch = [
        (1, "1路", "1路(A--B)", "普通公交", "021", "A", "B", False, Decimal("10.000")),
        (10, "1路", "1路(B--A)", "普通公交", "021", "B", "A", False, Decimal("9.000")),
        (2, "2路", "2路(环线)", "普通公交", "021", "C", "C", True, Decimal("8.000")),
        (3, "3路", "3路(D--E)", "普通公交", "021", "D", "E", False, None),
        (4, "4路", "4路(F--G)", "普通公交", "021", "F", "G", False, Decimal("1.000")),
    ]
    stops_batch = [
        (1, 1, Decimal("121.50"), Decimal("31.20")),
        (1, 2, Decimal("121.50"), Decimal("31.225")),
        (1, 3, Decimal("121.50"), Decimal("31.25")),
        (10, 1, Decimal("121.50"), Decimal("31.25")),
        (10, 2, Decimal("121.50"), Decimal("31.20")),
        (2, 1, Decimal("121.50"), Decimal("31.20")),
        (2, 2, Decimal("121.50"), Decimal("31.21")),
        (3, 1, Decimal("121.50"), Decimal("31.20")),
        (3, 2, Decimal("121.50"), Decimal("31.22")),
        (4, 1, Decimal("121.50"), Decimal("31.20")),
        (4, 2, Decimal("121.50"), Decimal("31.201")),
    ]
    fallback_paths_batch = [
        (3, 1, Decimal("121.50"), Decimal("31.20")),
        (3, 2, Decimal("121.50"), Decimal("31.21")),
        (3, 3, Decimal("121.50"), Decimal("31.22")),
    ]
    session = _MultiBatchSession([lines_batch, stops_batch, fallback_paths_batch])

    res = LineAnalyticsService(session).line_quality(amap_type="普通公交", limit=4)  # type: ignore[arg-type]

    assert res.total_lines == 4
    assert res.total_directions == 5
    assert res.valid_ratio_lines == 2
    assert res.excluded_loop_lines == 1
    assert res.excluded_short_or_incomplete_lines == 1
    assert res.high_detour_line_count == 1  # 1路 avg ratio ~1.71 > 1.4
    assert res.high_detour_share == 0.5
    assert res.valid_spacing_lines == 4

    top_group = res.items[0]
    assert top_group.line_name == "1路"
    assert top_group.direction_count == 2
    assert len(top_group.directions) == 2
    assert top_group.avg_distance_km == 9.5
    assert top_group.max_non_linear_ratio is not None
    assert top_group.non_linear_ratio is not None
    assert top_group.max_non_linear_ratio > top_group.non_linear_ratio

    line3 = next(i for i in res.items if i.line_name == "3路")
    assert line3.directions[0].distance_source == "polyline"
    assert 2.20 <= line3.avg_distance_km <= 2.25
    assert [i.line_name for i in res.items[-2:]] == ["2路", "4路"]


def test_service_coverage_counts_physical_lines_and_stop_unions() -> None:
    # 1路 has two directions; 2路 is overnight; 3路 missing times
    lines_batch = [
        (1, "021", "1路", time(6, 0), time(21, 0)),
        (10, "021", "1路", time(6, 30), time(21, 30)),
        (2, "021", "2路", time(23, 30), time(4, 30)),
        (3, "021", "3路", None, None),
    ]
    stops_batch = [
        (1, 101),
        (1, 102),
        (10, 102),
        (10, 103),
        (2, 102),
        (2, 104),
    ]
    session = _MultiBatchSession([lines_batch, stops_batch])

    res = LineAnalyticsService(session).service_coverage(amap_type="普通公交")  # type: ignore[arg-type]

    assert res.total_lines == 3
    assert res.total_directions == 4
    assert res.valid_time_lines == 2
    assert res.missing_time_lines == 1
    assert res.overnight_lines == 1
    assert res.night_covered_lines == 1
    assert len(res.items) == 24
    # At 10:00 both directions of 1路 operate -> 1 physical line, 3 distinct stops (101, 102, 103)
    assert res.items[10].operating_line_count == 1
    assert res.items[10].covered_stop_count == 3
    assert res.items[23].operating_line_count == 1
    assert res.items[23].covered_stop_count == 2


def test_line_attributes_deduplicates_physical_lines_across_directions() -> None:
    available_types_batch = [
        ("普通公交", "021", "1路"),
        ("普通公交", "021", "1路"),
        ("普通公交", "021", "2路"),
        ("地铁", "021", "11号线"),
        ("地铁", "021", "11号线"),
        ("地铁", "021", "11号线"),
    ]
    rows_batch = [
        ("021", "1路", "普通公交", "公司A", Decimal("2.00"), Decimal("2.00"), Decimal("4.000"), False),
        ("021", "1路", "普通公交", "公司A", Decimal("2.00"), Decimal("2.00"), Decimal("4.200"), False),
        ("021", "2路", "普通公交", "公司A", Decimal("3.00"), Decimal("7.00"), Decimal("12.000"), False),
        ("021", "3路", "普通公交", None, Decimal("0.00"), Decimal("0.00"), Decimal("26.000"), True),
        ("021", "4路", "普通公交", "公司B", Decimal("5.00"), Decimal("5.00"), None, None),
    ]
    session = _MultiBatchSession([available_types_batch, rows_batch])

    res = LineAnalyticsService(session).line_attributes(amap_type="普通公交")  # type: ignore[arg-type]

    assert res.available_types == ["普通公交", "地铁"]
    assert res.total_lines == 4
    assert res.total_directions == 5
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


def test_ring_suffix_lines_merge_into_single_physical_line() -> None:
    lines_batch = [
        (32, "地铁4号线外圈", "地铁4号线外圈(宜山路--宜山路)", "地铁", "021", "宜山路", "宜山路", True, Decimal("33.700")),
        (33, "地铁4号线内圈", "地铁4号线内圈(宜山路--宜山路)", "地铁", "021", "宜山路", "宜山路", True, Decimal("33.700")),
    ]
    stops_batch = [
        (32, 1, Decimal("121.42"), Decimal("31.18")),
        (32, 2, Decimal("121.44"), Decimal("31.19")),
        (33, 1, Decimal("121.42"), Decimal("31.18")),
        (33, 2, Decimal("121.44"), Decimal("31.19")),
    ]
    session = _MultiBatchSession([lines_batch, stops_batch])

    res = LineAnalyticsService(session).line_quality(amap_type="地铁", limit=10)  # type: ignore[arg-type]

    assert res.total_lines == 1
    assert res.total_directions == 2
    assert res.excluded_loop_lines == 1
    assert res.items[0].line_name == "地铁4号线"
    assert res.items[0].direction_count == 2
    assert sorted(d.line_name for d in res.items[0].directions) == ["地铁4号线内圈", "地铁4号线外圈"]


def test_openapi_registers_line_quality_routes() -> None:
    paths = app.openapi()["paths"]
    assert "/api/analytics/lines/quality" in paths
    assert "/api/analytics/lines/service-coverage" in paths
    assert "/api/analytics/lines/attributes" in paths
