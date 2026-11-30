"""HTTP contracts for database-only reads and line-ID error mapping."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime, time
from decimal import Decimal
from typing import Self
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

import app.services.transit as transit_service_module
from app.api.routes import lines as line_routes
from app.api.routes import stops as stop_routes
from app.core.time import SHANGHAI_TZ
from app.models.transit import BusLine, BusStop
from app.services.on_demand_sync import TransitNotFound, TransitUpstreamError
from app.services.transit import TransitService


class _Session(AbstractContextManager["_Session"]):
    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _Factory:
    def __call__(self) -> _Session:
        return _Session()


def _stop() -> BusStop:
    stop = BusStop(
        id=37,
        amap_stop_id="BV10024705",
        stop_name="赤峰路密云路(公交站)",
        normalized_name="赤峰路密云路(公交站)",
        longitude=Decimal("121.4979010"),
        latitude=Decimal("31.2814030"),
        city_code="021",
        line_membership_status="partial",
        unresolved_line_summaries=[
            {
                "amap_line_id": "310100016007",
                "line_name": "576路",
                "amap_name": "576路(曲阳路玉田路--芦恒路枢纽站)",
                "start_stop_name": "曲阳路玉田路",
                "end_stop_name": "芦恒路枢纽站",
                "reason": None,
            }
        ],
    )
    stop.coordinate_system = "GCJ02"
    return stop


def test_stop_lines_is_database_only_and_makes_no_upstream_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync_calls = 0

    def forbidden_sync() -> object:
        nonlocal sync_calls
        sync_calls += 1
        raise AssertionError("stop-lines must not construct an Amap client")

    monkeypatch.setattr(stop_routes, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(stop_routes, "_sync", forbidden_sync)
    monkeypatch.setattr(stop_routes.TransitService, "get_stop", lambda self, stop_id: _stop())
    monkeypatch.setattr(stop_routes.TransitService, "get_lines_for_stop", lambda self, stop_id: [])

    body = stop_routes.get_stop_lines(37).model_dump(mode="json")

    assert body["data_source"] == "database"
    assert body["partial"] is True
    assert body["lines"] == []
    assert body["unresolved_summaries"][0]["amap_line_id"] == "310100016007"
    assert sync_calls == 0


class _RaisingSync:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def backfill_line(self, *, amap_line_id: str, refresh: bool = False) -> int:
        raise self.error


class _RefreshSync:
    def __init__(self) -> None:
        self.refresh: bool | None = None

    def backfill_line(self, *, amap_line_id: str, refresh: bool = False) -> int:
        self.refresh = refresh
        return 77


def test_line_by_amap_forwards_explicit_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync = _RefreshSync()
    line = BusLine(
        id=19,
        amap_line_id="310100024547",
        line_name="576路",
        amap_name="576路(曲阳路玉田路--芦恒路枢纽站)",
        city_code="021",
        polyline_raw="121.1,31.1;121.2,31.2",
    )
    monkeypatch.setattr(line_routes, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(line_routes, "_sync", lambda: sync)
    monkeypatch.setattr(
        line_routes.TransitService,
        "get_line_by_amap_id",
        lambda self, line_id: line,
    )

    body = line_routes.get_line_by_amap("310100024547", refresh=True)

    assert sync.refresh is True
    assert body.data_source == "amap"
    assert body.ingestion_run_id == 77


@pytest.mark.parametrize(
    "error,status_code,code",
    [
        (TransitNotFound("高德和本地数据库均未找到线路"), 404, "NOT_FOUND_AFTER_AMAP"),
        (TransitUpstreamError("AMAP_UNAVAILABLE", "高德不可用", status_code=503), 503, "AMAP_UNAVAILABLE"),
        (TransitUpstreamError("AMAP_BUSINESS_ERROR", "高德业务错误", status_code=502), 502, "AMAP_BUSINESS_ERROR"),
    ],
)
def test_line_by_amap_maps_service_errors_to_http_contract(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    status_code: int,
    code: str,
) -> None:
    monkeypatch.setattr(line_routes, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(
        line_routes.TransitService, "get_line_by_amap_id", lambda self, line_id: None
    )
    monkeypatch.setattr(line_routes, "_sync", lambda: _RaisingSync(error))

    with pytest.raises(HTTPException) as raised:
        line_routes.get_line_by_amap("not-in-database")

    assert raised.value.status_code == status_code
    assert raised.value.detail["code"] == code


def test_line_response_resolves_exact_reverse_line_and_skips_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        transit_service_module,
        "now_shanghai",
        lambda: datetime(2026, 8, 9, 22, 10, tzinfo=SHANGHAI_TZ),
    )

    session = Mock()
    session.execute.return_value.first.return_value = (49, "地铁11号线(嘉定北--迪士尼)")
    line_11 = BusLine(
        id=48,
        amap_line_id="310100027602",
        amap_reverse_line_id="310100027601",
        line_name="地铁11号线",
        amap_name="地铁11号线(迪士尼--嘉定北)",
        city_code="021",
        first_departure_time=time(6, 0),
        last_departure_time=time(22, 30),
        loop_flag=False,
        polyline_raw="121.1,31.1;121.2,31.2",
        is_active=True,
    )
    res = TransitService(session).line_response(line_11, data_source="database")
    assert res.operating_status == "closing_soon"
    assert res.reverse_line_id == 49
    assert res.reverse_amap_name == "地铁11号线(嘉定北--迪士尼)"

    loop_session = Mock()
    loop_line = BusLine(
        id=99,
        amap_line_id="LOOP1",
        amap_reverse_line_id="LOOP1R",
        line_name="环线1路",
        amap_name="环线1路(环线)",
        city_code="021",
        loop_flag=True,
        polyline_raw="121.1,31.1;121.2,31.2",
        is_active=True,
    )
    loop_res = TransitService(loop_session).line_response(loop_line, data_source="database")
    assert loop_res.reverse_line_id is None
    loop_session.execute.assert_not_called()
