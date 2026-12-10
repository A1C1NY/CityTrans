"""Response contracts for database-first transit queries."""

from datetime import time
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.service_hours import OperatingStatus

DataSource = Literal["database", "amap"]
CoordinateSystem = Literal["WGS84", "GCJ02"]
TripSortBy = Literal["recommended", "min_transfers", "min_stops"]


class TransitSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StopItem(TransitSchema):
    id: int
    amap_stop_id: str | None
    stop_name: str
    longitude: Decimal
    latitude: Decimal
    coordinate_system: Literal["GCJ02"] = "GCJ02"
    city_code: str | None


class LineItem(TransitSchema):
    id: int
    amap_line_id: str
    amap_reverse_line_id: str | None
    line_name: str
    amap_name: str
    city_code: str | None
    start_stop_name: str | None
    end_stop_name: str | None
    first_departure_time: time | None
    last_departure_time: time | None
    loop_flag: bool | None
    company_name: str | None
    distance_km: Decimal | None
    basic_price: Decimal | None
    total_price: Decimal | None
    ui_color: str | None


class LineStopItem(TransitSchema):
    sequence_no: int
    stop: StopItem


class UnresolvedLineSummary(TransitSchema):
    amap_line_id: str
    line_name: str
    amap_name: str
    start_stop_name: str | None = None
    end_stop_name: str | None = None
    reason: str | None = None


class StopSearchResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    items: list[StopItem]


class LineSearchResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    items: list[LineItem]


class StopResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    stop: StopItem


class StopLinesResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    stop: StopItem
    lines: list[LineItem]
    unresolved_summaries: list[UnresolvedLineSummary] = Field(default_factory=list)
    partial: bool


class LineResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    line: LineItem
    operating_status: OperatingStatus = "unknown"
    reverse_line_id: int | None = None
    reverse_amap_name: str | None = None


class LineStopsResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    line: LineItem
    stops: list[LineStopItem]


class LineMapResponse(TransitSchema):
    data_source: DataSource
    ingestion_run_id: int | None = None
    line: LineItem
    start_stop_name: str | None
    end_stop_name: str | None
    geojson: dict[str, Any]


class ErrorBody(BaseModel):
    code: str
    message: str


class NearbyStopLineBrief(TransitSchema):
    id: int
    line_name: str
    amap_name: str
    amap_type: str | None = None
    start_stop_name: str | None = None
    end_stop_name: str | None = None
    ui_color: str | None = None


class NearbyStopItem(TransitSchema):
    stop: StopItem
    distance_m: float
    line_count: int
    physical_line_count: int
    lines: list[NearbyStopLineBrief] = Field(default_factory=list)


class NearbyStopsResponse(TransitSchema):
    data_source: Literal["database"] = "database"
    center_wgs84: tuple[float, float]
    center_gcj02: tuple[float, float]
    radius_m: int
    total_stops: int
    distinct_line_count: int
    items: list[NearbyStopItem]


class TripStopBrief(TransitSchema):
    id: int
    stop_name: str
    longitude: Decimal
    latitude: Decimal
    wgs84: tuple[float, float]


class TripSegment(TransitSchema):
    line_id: int
    line_name: str
    amap_name: str
    amap_type: str | None = None
    ui_color: str | None = None
    operating_status: OperatingStatus = "unknown"
    first_departure_time: time | None = None
    last_departure_time: time | None = None
    basic_price: Decimal | None = None
    total_price: Decimal | None = None
    board_stop: TripStopBrief
    alight_stop: TripStopBrief
    board_sequence_no: int
    alight_sequence_no: int
    ride_stop_count: int
    pass_stops: list[TripStopBrief] = Field(default_factory=list)
    path_wgs84: list[tuple[float, float]] = Field(default_factory=list)


class TripTransfer(TransitSchema):
    from_stop: TripStopBrief
    to_stop: TripStopBrief
    walk_distance_m: float
    same_stop: bool
    same_name: bool


class TripPlanItem(TransitSchema):
    plan_id: str
    transfer_count: int
    total_ride_stops: int
    total_walk_m: float
    estimated_fare: Decimal | None = None
    all_operating: bool
    segments: list[TripSegment]
    transfer: TripTransfer | None = None


class TripPlanResponse(TransitSchema):
    data_source: Literal["database"] = "database"
    origin_query: str
    destination_query: str
    city_code: str
    matched_origin_stops: list[TripStopBrief] = Field(default_factory=list)
    matched_destination_stops: list[TripStopBrief] = Field(default_factory=list)
    total_plans: int
    items: list[TripPlanItem]
