"""Fixed-data analytics calculations and API contract tests."""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.api.dependencies import require_roles
from app.api.routes.analytics import _bbox, weekday_weekend_comparison as weekday_weekend_route
from app.core.time import SHANGHAI_TZ
from app.geo.grid import parse_bbox
from app.main import app
from app.models.transit import BusLine, BusStop
from app.services.analytics import (
    AnalyticsService,
    _distribution_items,
    normalize_range,
)


def _local(day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(2026, 8, day, hour, minute, tzinfo=SHANGHAI_TZ).replace(tzinfo=None)


class _RowsSession:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows
        self.statement: object | None = None

    def execute(self, statement: object) -> list[tuple[object, ...]]:
        self.statement = statement
        return self.rows


def test_stop_heatmap_counts_distinct_stops_per_grid() -> None:
    session = _RowsSession(
        [
            (1, Decimal("121.5000000"), Decimal("31.2000000")),
            (2, Decimal("121.5001000"), Decimal("31.2001000")),
            (2, Decimal("121.5001000"), Decimal("31.2001000")),
        ]
    )

    response = AnalyticsService(session).stop_heatmap(  # type: ignore[arg-type]
        parse_bbox("121.49,31.19,121.51,31.21"), 300
    )

    assert response.data_source == "database"
    assert len(response.geojson["features"]) == 1
    assert response.geojson["features"][0]["properties"] == {
        "metric": "stop_density",
        "weight": 2,
        "grid_size_m": 300,
    }
    assert response.geojson["metadata"]["coordinate_system"] == "WGS84"


def test_line_heatmap_deduplicates_each_direction_per_grid() -> None:
    session = _RowsSession(
        [
            (10, 1, Decimal("121.5000000"), Decimal("31.2000000")),
            (10, 2, Decimal("121.5005000"), Decimal("31.2000000")),
            (11, 1, Decimal("121.5001000"), Decimal("31.2001000")),
            (11, 2, Decimal("121.5006000"), Decimal("31.2001000")),
        ]
    )

    response = AnalyticsService(session).line_heatmap(  # type: ignore[arg-type]
        parse_bbox("121.49,31.19,121.51,31.21"), 2000
    )

    assert len(response.geojson["features"]) == 1
    assert response.geojson["features"][0]["properties"]["weight"] == 2
    assert response.geojson["features"][0]["properties"]["metric"] == "line_density"


def test_hour_distribution_always_returns_24_zero_filled_buckets() -> None:
    items = _distribution_items(
        [_local(10, 8), _local(10, 8, 30)],
        _local(10),
        _local(11),
        "hour",
    )

    assert len(items) == 24
    assert items[8].detail_view_count == 2
    assert sum(item.detail_view_count for item in items) == 2


def test_day_and_weekday_hour_distributions_are_zero_filled() -> None:
    day_items = _distribution_items(
        [_local(11, 9)],
        _local(10),
        _local(13),
        "day",
    )
    weekday_items = _distribution_items(
        [_local(11, 9)],
        _local(10),
        _local(13),
        "weekday_hour",
    )

    assert [item.detail_view_count for item in day_items] == [0, 1, 0]
    assert len(weekday_items) == 168
    assert sum(item.detail_view_count for item in weekday_items) == 1


def test_time_range_uses_shanghai_and_left_closed_right_open_sql() -> None:
    start, end = normalize_range(_local(10), _local(11))

    assert start == _local(10)
    assert end == _local(11)

    session = _RowsSession([(3, "赤峰路密云路", 4, 2)])
    response = AnalyticsService(session).stop_popularity(  # type: ignore[arg-type]
        _local(10), _local(11), 10
    )
    sql = str(session.statement)
    assert "stop_view_events.viewed_at >=" in sql
    assert "stop_view_events.viewed_at <" in sql
    assert response.metric_name == "站点详情访问次数"
    assert response.items[0].detail_view_count == 4
    assert response.items[0].unique_user_count == 2


def test_distribution_filters_passengers_by_default() -> None:
    stop = BusStop(
        id=7,
        stop_name="测试站",
        normalized_name="测试站",
        longitude=Decimal("121.5"),
        latitude=Decimal("31.2"),
        is_active=True,
    )
    session = Mock()
    session.scalar.return_value = stop
    session.scalars.return_value = [_local(11, 9)]

    response = AnalyticsService(session).stop_view_distribution(
        7, _local(11), _local(12), "hour", "passenger"
    )

    assert response is not None
    assert response.items[9].detail_view_count == 1
    statement = str(session.scalars.call_args.args[0])
    assert "stop_view_events.actor_role" in statement


def test_analytics_permission_and_bbox_error_contracts() -> None:
    analyst = SimpleNamespace(role="analyst")
    admin = SimpleNamespace(role="admin")
    passenger = SimpleNamespace(role="passenger")
    dependency = require_roles("analyst", "admin")

    assert dependency(analyst).role == "analyst"
    assert dependency(admin).role == "admin"
    with pytest.raises(HTTPException) as forbidden:
        dependency(passenger)
    assert forbidden.value.status_code == 403
    with pytest.raises(HTTPException) as invalid_bbox:
        _bbox("122,32,121,31")
    assert invalid_bbox.value.status_code == 422
    assert invalid_bbox.value.detail["code"] == "INVALID_BBOX"


class _MultiRowsSession:
    def __init__(self, batches: list[list[tuple[object, ...]]]) -> None:
        self.batches = list(batches)
        self.statements: list[object] = []

    def execute(self, statement: object) -> list[tuple[object, ...]]:
        self.statements.append(statement)
        return self.batches.pop(0) if self.batches else []


def test_stop_view_heatmap_sums_view_weights_and_filters_passenger() -> None:
    session = _RowsSession(
        [
            (1, Decimal("121.5000000"), Decimal("31.2000000"), 12),
            (2, Decimal("121.5001000"), Decimal("31.2001000"), 8),
        ]
    )

    response = AnalyticsService(session).stop_view_heatmap(  # type: ignore[arg-type]
        parse_bbox("121.49,31.19,121.51,31.21"),
        500,
        _local(10),
        _local(11),
        "passenger",
    )

    assert response.metric == "stop_view_heat"
    assert len(response.geojson["features"]) == 1
    assert response.geojson["features"][0]["properties"]["weight"] == 20
    assert response.geojson["metadata"]["max_weight"] == 20
    assert response.geojson["metadata"]["total_views"] == 20
    sql = str(session.statement)
    assert "stop_view_events.actor_role" in sql


def test_entry_point_distribution_zero_fills_and_computes_shares() -> None:
    stop_session = _RowsSession([("search", 60, 20), ("favorite", 40, 10)])
    stop_res = AnalyticsService(stop_session).entry_point_distribution(  # type: ignore[arg-type]
        "stop", _local(10), _local(11)
    )
    assert stop_res.total_views == 100
    assert [item.entry_point for item in stop_res.items] == ["search", "favorite", "line_map", "direct"]
    assert stop_res.items[0].share == 0.6
    assert stop_res.items[1].share == 0.4
    assert stop_res.items[2].detail_view_count == 0

    line_session = _RowsSession([("direct", 5, 2)])
    line_res = AnalyticsService(line_session).entry_point_distribution(  # type: ignore[arg-type]
        "line", _local(10), _local(11)
    )
    assert [item.entry_point for item in line_res.items] == ["direct", "search", "favorite"]


def test_favorite_conversion_computes_rate_and_respects_min_views_and_limit() -> None:
    session = _MultiRowsSession(
        [
            [
                (1, "人民广场", 100, 20),
                (2, "世纪大道", 50, 10),
                (3, "冷门站", 2, 0),
            ],
            [(1, 15), (2, 2), (3, 1)],
            [(1, 12), (2, 1)],
        ]
    )

    response = AnalyticsService(session).favorite_conversion(  # type: ignore[arg-type]
        "stop", _local(10), _local(11), limit=2, min_views=10, actor_scope="passenger"
    )

    assert response.total_views == 152
    assert response.total_favorites == 18
    assert [item.target_id for item in response.items] == [1, 2]
    assert response.items[0].conversion_rate == 0.6
    assert response.items[1].conversion_rate == 0.1
    assert any("users.role" in str(stmt) for stmt in session.statements)


def test_weekday_weekend_comparison_calculates_daily_averages_and_handles_missing_name() -> None:
    # 2026-08-10 is Monday (5 weekdays: Aug 10-14; 2 weekend days: Aug 15-16)
    session = Mock()
    session.scalars.return_value = [
        _local(10, 8),
        _local(11, 8),
        _local(12, 8),
        _local(13, 8),
        _local(14, 8),
        _local(15, 10),
        _local(16, 10),
    ]

    response = AnalyticsService(session).weekday_weekend_comparison(
        "stop", _local(10), _local(17), "all"
    )

    assert response is not None
    assert response.weekday_days == 5
    assert response.weekend_days == 2
    assert response.weekday_total_views == 5
    assert response.weekend_total_views == 2
    assert response.weekday_daily_avg == 1.0
    assert response.weekend_daily_avg == 1.0
    assert response.items[8].weekday_avg == 1.0
    assert response.items[10].weekend_avg == 1.0

    missing_session = Mock()
    missing_session.execute.return_value = []
    with pytest.raises(HTTPException) as not_found:
        weekday_weekend_route(
            session=missing_session,
            _user=SimpleNamespace(role="analyst"),
            start_at=_local(10),
            end_at=_local(17),
            target_type="stop",
            actor_scope="all",
            name="不存在站",
        )
    assert not_found.value.status_code == 404


def test_line_popularity_groups_directions_with_exact_uv_and_subtable() -> None:
    # Query 1: all active directions + views (includes 地铁4号线内圈 & 外圈 -> 地铁4号线)
    # Query 2: distinct (line_id, user_id) for top directions
    session = _MultiRowsSession(
        [
            [
                (101, "021", "地铁11号线", "地铁11号线(迪士尼--嘉定北)", "迪士尼", "嘉定北", 15, 2),
                (102, "021", "地铁11号线", "地铁11号线(嘉定北--迪士尼)", "嘉定北", "迪士尼", 0, 0),
                (301, "021", "地铁4号线内圈", "地铁4号线内圈(宜山路--宜山路)", "宜山路", "宜山路", 6, 2),
                (302, "021", "地铁4号线外圈", "地铁4号线外圈(宜山路--宜山路)", "宜山路", "宜山路", 4, 2),
                (201, "021", "123路", "123路(A--B)", "A", "B", 5, 2),
            ],
            [
                (101, 1),
                (101, 2),
                (301, 1),
                (301, 2),
                (302, 2),
                (302, 3),  # user 2 viewed both 内圈 and 外圈 -> exact UV for 地铁4号线 is 3
                (201, 1),
                (201, 4),
            ],
        ]
    )

    res = AnalyticsService(session).line_popularity(  # type: ignore[arg-type]
        _local(10), _local(11), limit=10, actor_scope="passenger"
    )

    assert len(res.items) == 3
    line11 = res.items[0]
    assert line11.line_name == "地铁11号线"
    assert line11.direction_count == 2
    assert line11.detail_view_count == 15
    assert line11.unique_user_count == 2
    assert [d.line_id for d in line11.directions] == [101, 102]
    assert line11.directions[1].detail_view_count == 0

    line4 = res.items[1]
    assert line4.line_name == "地铁4号线"
    assert line4.direction_count == 2
    assert line4.detail_view_count == 10
    assert line4.unique_user_count == 3
    assert [d.line_name for d in line4.directions] == ["地铁4号线内圈", "地铁4号线外圈"]
    assert any("line_view_events.actor_role" in str(stmt) for stmt in session.statements)


def test_line_favorite_conversion_deduplicates_viewers_and_favorites_across_directions() -> None:
    # User 1 viewed dir 101 and favorited dir 102; User 2 viewed dir 102 (not favorited)
    # Cross-direction: unique_viewer_count=2, favorited_viewer_count=1 -> conversion_rate=0.5
    session = _MultiRowsSession(
        [
            # Query 1: all active directions + views
            [
                (101, "021", "地铁11号线", "地铁11号线(A--B)", "A", "B", 3, 1),
                (102, "021", "地铁11号线", "地铁11号线(B--A)", "B", "A", 2, 1),
                (201, "021", "冷门线", "冷门线(C--D)", "C", "D", 1, 1),
            ],
            # Query 2: distinct viewers per physical line
            [("021", "地铁11号线", 1), ("021", "地铁11号线", 2), ("021", "冷门线", 3)],
            # Query 3: active favorite lines
            [(102, "021", "地铁11号线", 1)],
            # Query 4: per-direction favorited viewers
            [],
        ]
    )

    res = AnalyticsService(session).favorite_conversion(  # type: ignore[arg-type]
        "line", _local(10), _local(11), limit=10, min_views=2, actor_scope="all"
    )

    assert res.total_views == 6
    assert res.total_favorites == 1
    assert len(res.items) == 1
    item = res.items[0]
    assert item.target_name == "地铁11号线"
    assert item.direction_count == 2
    assert item.detail_view_count == 5
    assert item.unique_viewer_count == 2
    assert item.favorited_viewer_count == 1
    assert item.favorite_count == 1
    assert item.conversion_rate == 0.5
    assert len(item.directions) == 2


def test_line_view_distribution_by_name_and_weekday_weekend_merge_all_directions() -> None:
    dist_session = Mock()
    dist_session.execute.side_effect = [
        [],  # exact match empty for "地铁4号线"
        [(301, "地铁4号线内圈"), (302, "地铁4号线外圈"), (303, "上海地铁4号线接驳线")],
    ]
    dist_session.scalars.return_value = [_local(10, 8), _local(10, 8)]

    dist_res = AnalyticsService(dist_session).line_view_distribution_by_name(
        "地铁4号线", _local(10), _local(11), "hour", "all"
    )
    assert dist_res is not None
    assert dist_res.line_name == "地铁4号线"
    assert dist_res.direction_count == 2
    assert dist_res.items[8].detail_view_count == 2
    second_stmt = str(dist_session.scalars.call_args.args[0])
    assert "line_view_events.line_id IN" in second_stmt

    ww_session = Mock()
    ww_session.execute.return_value = [(101, "地铁11号线"), (102, "地铁11号线")]
    ww_session.scalars.return_value = [_local(10, 9), _local(15, 11)]
    ww_res = AnalyticsService(ww_session).weekday_weekend_comparison(
        "line", _local(10), _local(17), "all", "地铁11号线"
    )
    assert ww_res is not None
    assert ww_res.matched_count == 2
    assert ww_res.weekday_total_views == 1
    assert ww_res.weekend_total_views == 1


def test_openapi_registers_deep_analytics_routes() -> None:
    paths = app.openapi()["paths"]
    assert "/api/analytics/heatmaps/stop-views" in paths
    assert "/api/analytics/entry-points" in paths
    assert "/api/analytics/favorite-conversion" in paths
    assert "/api/analytics/weekday-weekend" in paths
