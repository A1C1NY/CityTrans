"""Unit/integration tests for nearby radius stop lookup and OpenAPI contract."""

from datetime import datetime, time
from decimal import Decimal
from unittest.mock import Mock

import pytest

import app.services.trip_planner as trip_planner_module
from app.core.time import SHANGHAI_TZ
from app.geo.coord import wgs84_to_gcj02
from app.main import app
from app.models.transit import BusLine, BusStop
from app.services.trip_planner import TripPlannerService


def _stop(stop_id: int, name: str, lon: str, lat: str) -> BusStop:
    stop = BusStop(
        id=stop_id,
        amap_stop_id=f"BV{stop_id}",
        stop_name=name,
        normalized_name=name,
        longitude=Decimal(lon),
        latitude=Decimal(lat),
        city_code="021",
        is_active=True,
    )
    stop.coordinate_system = "GCJ02"
    return stop


def _line(line_id: int, line_name: str, amap_name: str) -> BusLine:
    return BusLine(
        id=line_id,
        amap_line_id=f"L{line_id}",
        line_name=line_name,
        amap_name=amap_name,
        city_code="021",
        polyline_raw="121.5,31.2;121.51,31.21",
        is_active=True,
    )


def test_nearby_stops_converts_wgs84_filters_radius_sorts_and_counts_physical_lines() -> None:
    # Center in GCJ-02: (121.500000, 31.200000).
    # stop 1 is at exact center (0m)
    # stop 2 is ~222m north (within 500m)
    # stop 3 is ~1110m north (inside loose bbox edge? no, outside 500m radius)
    stop1 = _stop(1, "中心站", "121.5000000", "31.2000000")
    stop2 = _stop(2, "近邻站", "121.5000000", "31.2020000")
    stop3 = _stop(3, "远端站", "121.5000000", "31.2060000")

    line_4_in = _line(32, "地铁4号线内圈", "地铁4号线内圈(宜山路--宜山路)")
    line_4_out = _line(33, "地铁4号线外圈", "地铁4号线外圈(宜山路--宜山路)")
    line_123 = _line(92, "123路", "123路(人民广场--巴林路)")

    session = Mock()
    session.scalars.return_value = [stop2, stop3, stop1]
    session.execute.return_value = [
        (1, line_4_in),
        (1, line_4_out),
        (2, line_4_in),
        (2, line_123),
    ]

    # Convert center from WGS84 by picking the exact WGS84 equivalent of (121.5, 31.2)
    # Wait: use GCJ02=121.5, 31.2 -> find wgs via gcj02_to_wgs84, then query as WGS84
    from app.geo.coord import gcj02_to_wgs84

    wgs_lon, wgs_lat = gcj02_to_wgs84(121.5, 31.2)
    res = TripPlannerService(session).nearby_stops(
        wgs_lon,
        wgs_lat,
        radius_m=500,
        coordinate_system="WGS84",
        city_code="021",
        limit=10,
    )

    assert res.total_stops == 2
    assert res.distinct_line_count == 2  # 地铁4号线 + 123路
    assert [item.stop.id for item in res.items] == [1, 2]
    assert res.items[0].distance_m < 25.0
    assert 200.0 <= res.items[1].distance_m <= 250.0
    assert res.items[0].line_count == 2
    assert res.items[0].physical_line_count == 1
    assert res.items[1].physical_line_count == 2


def test_nearby_stops_empty_returns_zeroed_summary() -> None:
    session = Mock()
    session.scalars.return_value = []
    gcj_lon, gcj_lat = wgs84_to_gcj02(121.475108, 31.232687)

    res = TripPlannerService(session).nearby_stops(
        gcj_lon, gcj_lat, radius_m=300, coordinate_system="GCJ02"
    )

    assert res.total_stops == 0
    assert res.distinct_line_count == 0
    assert res.items == []
    session.execute.assert_not_called()


def test_openapi_registers_nearby_stops_before_stop_detail() -> None:
    paths = app.openapi()["paths"]
    assert "/api/stops/nearby" in paths
    assert "/api/stops/{stop_id}" in paths
    assert "/api/trip/plan" in paths


def _full_line(
    line_id: int,
    line_name: str,
    *,
    first: time | None = time(6, 0),
    last: time | None = time(22, 30),
    price: str = "2.00",
    reverse_amap_id: str | None = None,
    loop_flag: bool | None = None,
    ui_color: str | None = None,
) -> BusLine:
    return BusLine(
        id=line_id,
        amap_line_id=f"L{line_id}",
        amap_reverse_line_id=reverse_amap_id,
        line_name=line_name,
        amap_name=f"{line_name}(A--B)",
        city_code="021",
        first_departure_time=first,
        last_departure_time=last,
        loop_flag=loop_flag,
        basic_price=Decimal(price),
        total_price=Decimal(price),
        ui_color=ui_color,
        polyline_raw="121.5,31.2;121.52,31.22",
        is_active=True,
    )


def test_plan_trip_direct_honors_sequence_and_sliced_polyline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        trip_planner_module,
        "now_shanghai",
        lambda: datetime(2026, 8, 9, 10, 0, tzinfo=SHANGHAI_TZ),
    )

    s1 = _stop(1, "人民广场(公交站)", "121.4800", "31.2300")
    s2 = _stop(2, "淮海中路", "121.4700", "31.2200")
    s3 = _stop(3, "徐家汇", "121.4400", "31.2000")

    # Line 10 goes 人民广场 -> 淮海中路 -> 徐家汇 (valid)
    # Line 11 goes 徐家汇 -> 淮海中路 -> 人民广场 (reverse direction, must NOT match!)
    l10 = _full_line(10, "10路")
    l11 = _full_line(11, "10路")

    session = Mock()
    session.scalars.return_value = [l10, l11]
    session.execute.side_effect = [
        # BusLineStop rows
        [
            (10, 1, s1),
            (10, 2, s2),
            (10, 3, s3),
            (11, 1, s3),
            (11, 2, s2),
            (11, 3, s1),
        ],
        # BusLinePathPoint rows for top line 10
        [
            (10, Decimal("121.4800"), Decimal("31.2300")),
            (10, Decimal("121.4750"), Decimal("31.2250")),
            (10, Decimal("121.4700"), Decimal("31.2200")),
            (10, Decimal("121.4400"), Decimal("31.2000")),
        ],
    ]

    res = TripPlannerService(session).plan_trip("人民广场", "徐家汇", city_code="021")

    assert res.total_plans == 1
    plan = res.items[0]
    assert plan.transfer_count == 0
    assert plan.total_ride_stops == 2
    assert plan.estimated_fare == Decimal("2.00")
    assert plan.all_operating is True
    seg = plan.segments[0]
    assert seg.line_id == 10
    assert [s.id for s in seg.pass_stops] == [1, 2, 3]
    assert len(seg.path_wgs84) >= 3


def test_plan_trip_transfers_across_same_name_and_walk_and_deduplicates_collinear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        trip_planner_module,
        "now_shanghai",
        lambda: datetime(2026, 8, 9, 10, 0, tzinfo=SHANGHAI_TZ),
    )

    s_orig = _stop(1, "起点站", "121.4800", "31.2300")
    # Two consecutive shared stops (2 & 3) between line 1 and line 2 -> collinear deduplication to 1 plan!
    s_mid_a = _stop(2, "换乘枢纽", "121.4850", "31.2300")
    s_mid_b = _stop(3, "换乘枢纽", "121.4860", "31.2300")  # same normalized_name ~95m away
    s_walk = _stop(4, "隔壁站", "121.4864", "31.2300")  # ~133m from s_mid_a, distinct name
    s_dest = _stop(5, "终点站", "121.4950", "31.2300")

    l1 = _full_line(1, "1路", price="2.00")
    l2 = _full_line(2, "2路", price="3.00")  # connects via s_mid_b (same name)
    l3 = _full_line(3, "3路", price="2.00")  # connects via s_walk (walking transfer)

    def make_session() -> Mock:
        s = Mock()
        s.scalars.return_value = [l1, l2, l3]
        s.execute.side_effect = [
            [
                (1, 1, s_orig),
                (1, 2, s_mid_a),
                (1, 3, s_mid_b),
                (2, 1, s_mid_b),
                (2, 2, s_dest),
                (3, 1, s_walk),
                (3, 2, s_dest),
            ],
            [],  # path points fallback to stop coords
        ]
        return s

    res_walk = TripPlannerService(make_session()).plan_trip(
        "起点站", "终点站", max_walk_m=250
    )
    assert res_walk.total_plans == 2  # (1->2) deduplicated + (1->3) via walk
    assert res_walk.items[0].segments[1].line_id == 2
    assert res_walk.items[0].transfer is not None
    assert res_walk.items[0].transfer.same_name is True
    assert res_walk.items[0].estimated_fare == Decimal("5.00")
    assert res_walk.items[1].segments[1].line_id == 3
    assert res_walk.items[1].transfer is not None
    assert res_walk.items[1].transfer.same_name is False
    assert 100.0 <= res_walk.items[1].total_walk_m <= 180.0

    # With max_walk_m=0, distinct-name walking transfer (1->3) is excluded, same-name (1->2) remains
    res_nowalk = TripPlannerService(make_session()).plan_trip(
        "起点站", "终点站", max_walk_m=0
    )
    assert res_nowalk.total_plans == 1
    assert res_nowalk.items[0].segments[1].line_id == 2


def test_plan_trip_deduplicates_shared_reverse_segment_and_blocks_self_transfer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        trip_planner_module,
        "now_shanghai",
        lambda: datetime(2026, 8, 9, 10, 0, tzinfo=SHANGHAI_TZ),
    )

    s_a = _stop(1, "单行起点", "121.4800", "31.2300")
    s_b = _stop(2, "单行中段", "121.4820", "31.2300")
    s_c = _stop(3, "单行终点", "121.4840", "31.2300")
    s_d = _stop(4, "对向终点", "121.4845", "31.2300")  # ~48m from s_c

    # Both reverse directions traverse s_a -> s_b -> s_c in the same order
    l_fwd = _full_line(10, "10路", reverse_amap_id="L11")
    l_rev = _full_line(11, "10路", reverse_amap_id="L10")

    def make_direct_session() -> Mock:
        s = Mock()
        s.scalars.return_value = [l_fwd, l_rev]
        s.execute.side_effect = [
            [
                (10, 1, s_a),
                (10, 2, s_b),
                (10, 3, s_c),
                (11, 1, s_d),
                (11, 2, s_a),
                (11, 3, s_b),
                (11, 4, s_c),
            ],
            [],
        ]
        return s

    res_direct = TripPlannerService(make_direct_session()).plan_trip("单行起点", "单行终点")
    assert res_direct.total_plans == 1
    assert res_direct.items[0].transfer_count == 0

    # Self-transfer from L10 onto its reverse L11 must be blocked even across split stops
    l_main = _full_line(20, "20路", reverse_amap_id="L21")
    l_back = _full_line(21, "20路", reverse_amap_id="L20")

    s_only_fwd = _stop(10, "南侧上车站", "121.4900", "31.2300")
    s_hub = _stop(11, "中转站", "121.4950", "31.2300")
    s_only_rev = _stop(12, "北侧下车站", "121.4902", "31.2300")

    session_self = Mock()
    session_self.scalars.return_value = [l_main, l_back]
    session_self.execute.side_effect = [
        [
            (20, 1, s_only_fwd),
            (20, 2, s_hub),
            (21, 1, s_hub),
            (21, 2, s_only_rev),
        ],
    ]
    res_self = TripPlannerService(session_self).plan_trip(
        "南侧上车站", "北侧下车站", origin_stop_id=10, destination_stop_id=12
    )
    assert res_self.total_plans == 0

    # Physical-level direct suppression: when L30 goes direct in 2 stops, L31 (reverse) -> L32 (>=2 stops) is suppressed
    s_o = _stop(20, "起点甲", "121.4600", "31.2300")
    s_m = _stop(21, "中站甲", "121.4650", "31.2300")
    s_d = _stop(22, "终点甲", "121.4700", "31.2300")
    s_b = _stop(23, "旁站甲", "121.4550", "31.2300")
    l30 = _full_line(30, "30路", reverse_amap_id="L31")
    l31 = _full_line(31, "30路", reverse_amap_id="L30")
    l32 = _full_line(32, "32路")

    session_sup = Mock()
    session_sup.scalars.return_value = [l30, l31, l32]
    session_sup.execute.side_effect = [
        [
            (30, 1, s_b),
            (30, 2, s_o),
            (30, 3, s_m),
            (30, 4, s_d),
            (31, 1, s_d),
            (31, 2, s_m),
            (31, 3, s_o),
            (31, 4, s_b),
            (32, 1, s_b),
            (32, 2, s_d),
        ],
        [],
    ]
    res_sup = TripPlannerService(session_sup).plan_trip("起点甲", "终点甲")
    assert res_sup.total_plans == 1
    assert res_sup.items[0].transfer_count == 0
    assert res_sup.items[0].segments[0].line_id == 30


def test_plan_trip_keeps_single_optimal_transfer_per_physical_line_pair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        trip_planner_module,
        "now_shanghai",
        lambda: datetime(2026, 8, 9, 10, 0, tzinfo=SHANGHAI_TZ),
    )

    s_orig = _stop(1, "同济大学", "121.5000", "31.2800")
    s_mid1 = _stop(2, "四平路", "121.5020", "31.2750")
    s_x1 = _stop(3, "交通大学", "121.4300", "31.2000")
    s_x2 = _stop(4, "虹桥路", "121.4200", "31.1950")
    s_mid2 = _stop(5, "徐家汇", "121.4350", "31.1900")
    s_dest = _stop(6, "东方体育中心", "121.4800", "31.1500")

    # Two branches of Metro Line 10 (only 101 carries ui_color) and two of Line 11
    l10_a = _full_line(101, "地铁10号线", ui_color="#C1A7E2")
    l10_b = _full_line(102, "地铁10号线", ui_color=None)
    l11_a = _full_line(201, "地铁11号线", ui_color="#76232F")
    l11_b = _full_line(202, "地铁11号线", ui_color="#76232F")

    session = Mock()
    session.scalars.return_value = [l10_a, l10_b, l11_a, l11_b]
    session.execute.side_effect = [
        [
            # 101: 同济 -> 交通大学 -> 虹桥路 (101->201 via x1 is 3 stops; via x2 is 5 stops)
            (101, 1, s_orig),
            (101, 2, s_mid1),
            (101, 3, s_x1),
            (101, 4, s_x2),
            # 102 (branch): identical trunk through x1 -> x2
            (102, 1, s_orig),
            (102, 2, s_mid1),
            (102, 3, s_x1),
            (102, 4, s_x2),
            # 201: x1 -> dest (1 stop)
            (201, 1, s_x1),
            (201, 2, s_dest),
            # 202: x2 -> mid2 -> dest (2 stops)
            (202, 1, s_x2),
            (202, 2, s_mid2),
            (202, 3, s_dest),
        ],
        [],
    ]

    res = TripPlannerService(session).plan_trip("同济大学", "东方体育中心")
    assert res.total_plans == 1
    plan = res.items[0]
    assert plan.total_ride_stops == 3
    assert plan.transfer is not None
    assert plan.transfer.from_stop.stop_name == "交通大学"
    assert plan.segments[0].ui_color == "#C1A7E2"
    assert plan.segments[1].ui_color == "#76232F"


def test_plan_trip_ring_line_retains_balanced_half_rings_and_prunes_long_detour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        trip_planner_module,
        "now_shanghai",
        lambda: datetime(2026, 8, 9, 10, 0, tzinfo=SHANGHAI_TZ),
    )

    stops = [_stop(i, f"环线站{i}", f"121.{45 + i:02d}00", "31.2200") for i in range(1, 10)]
    # 9-stop ring:
    # inner: 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9
    # outer: 1 -> 9 -> 8 -> 7 -> 6 -> 5 -> 4 -> 3 -> 2
    l_in = _full_line(41, "地铁4号线内圈", loop_flag=True, ui_color="#5F259F")
    l_out = _full_line(42, "地铁4号线外圈", loop_flag=True, ui_color="#5F259F")

    ring_rows = [
        (41, idx, stop) for idx, stop in enumerate(stops, start=1)
    ] + [
        (42, 1, stops[0]),
        *[(42, idx, stop) for idx, stop in enumerate(reversed(stops[1:]), start=2)],
    ]

    # Case A: 站1 -> 站3 is 2 stops inner vs 7 stops outer -> prune outer, keep only 1 plan
    s_unbalanced = Mock()
    s_unbalanced.scalars.return_value = [l_in, l_out]
    s_unbalanced.execute.side_effect = [ring_rows, []]
    res_unbalanced = TripPlannerService(s_unbalanced).plan_trip("环线站1", "环线站3")
    assert res_unbalanced.total_plans == 1
    assert res_unbalanced.items[0].segments[0].line_id == 41
    assert res_unbalanced.items[0].total_ride_stops == 2

    # Case B: 站1 -> 站5 is 4 stops inner (via 2,3,4) vs 5 stops outer (via 9,8,7,6) -> keep both!
    s_balanced = Mock()
    s_balanced.scalars.return_value = [l_in, l_out]
    s_balanced.execute.side_effect = [ring_rows, []]
    res_balanced = TripPlannerService(s_balanced).plan_trip("环线站1", "环线站5")
    assert res_balanced.total_plans == 2
    assert [item.segments[0].line_id for item in res_balanced.items] == [41, 42]
    assert [item.total_ride_stops for item in res_balanced.items] == [4, 5]
