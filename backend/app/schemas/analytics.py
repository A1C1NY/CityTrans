"""Response contracts for database-only analytics endpoints."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

HeatmapMetric = Literal["stop_density", "line_density", "stop_view_heat"]
DistributionBucket = Literal["hour", "day", "weekday_hour"]
ActorScope = Literal["passenger", "all"]
TargetType = Literal["stop", "line"]


class AnalyticsSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HeatmapResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric: HeatmapMetric
    grid_size_m: int
    geojson: dict[str, Any]


class StopPopularityItem(AnalyticsSchema):
    stop_id: int
    stop_name: str
    detail_view_count: int = Field(description="站点详情访问次数")
    unique_user_count: int


class StopPopularityResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric_name: Literal["站点详情访问次数"] = "站点详情访问次数"
    items: list[StopPopularityItem]


class DistributionItem(AnalyticsSchema):
    bucket: int | date | str
    detail_view_count: int = Field(description="站点详情访问次数")


class StopViewDistributionResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric_name: Literal["站点详情访问次数"] = "站点详情访问次数"
    stop_id: int
    stop_name: str
    bucket: DistributionBucket
    actor_scope: ActorScope
    items: list[DistributionItem]


class LinePopularityDirectionItem(AnalyticsSchema):
    line_id: int
    line_name: str = ""
    amap_name: str
    start_stop_name: str | None = None
    end_stop_name: str | None = None
    detail_view_count: int = Field(description="线路详情访问次数")
    unique_user_count: int


class LinePopularityItem(AnalyticsSchema):
    line_id: int
    group_key: str = ""
    line_name: str
    city_code: str | None = None
    direction_count: int = 1
    detail_view_count: int = Field(description="线路详情访问次数")
    unique_user_count: int
    directions: list[LinePopularityDirectionItem] = Field(default_factory=list)


class LinePopularityResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric_name: Literal["线路详情访问次数"] = "线路详情访问次数"
    items: list[LinePopularityItem]


class LineViewDistributionResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric_name: Literal["线路详情访问次数"] = "线路详情访问次数"
    line_id: int
    line_name: str
    direction_count: int = 1
    bucket: DistributionBucket
    actor_scope: ActorScope
    items: list[DistributionItem]


class EntryPointItem(AnalyticsSchema):
    entry_point: str
    detail_view_count: int
    unique_user_count: int
    share: float


class EntryPointDistributionResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    target_type: TargetType
    actor_scope: ActorScope
    total_views: int
    items: list[EntryPointItem]


class FavoriteConversionDirectionItem(AnalyticsSchema):
    line_id: int
    line_name: str = ""
    amap_name: str
    start_stop_name: str | None = None
    end_stop_name: str | None = None
    detail_view_count: int
    unique_viewer_count: int
    favorite_count: int
    favorited_viewer_count: int
    conversion_rate: float


class FavoriteConversionItem(AnalyticsSchema):
    target_id: int
    group_key: str = ""
    target_name: str
    direction_count: int = 1
    detail_view_count: int
    unique_viewer_count: int
    favorite_count: int
    favorited_viewer_count: int
    conversion_rate: float
    directions: list[FavoriteConversionDirectionItem] = Field(default_factory=list)


class FavoriteConversionResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    target_type: TargetType
    actor_scope: ActorScope
    total_views: int
    total_favorites: int
    items: list[FavoriteConversionItem]


class WeekdayWeekendHourItem(AnalyticsSchema):
    hour: int
    weekday_views: int
    weekend_views: int
    weekday_avg: float
    weekend_avg: float


class WeekdayWeekendResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    target_type: TargetType
    target_name: str | None = None
    matched_count: int | None = None
    actor_scope: ActorScope
    weekday_days: int
    weekend_days: int
    weekday_total_views: int
    weekend_total_views: int
    weekday_daily_avg: float
    weekend_daily_avg: float
    items: list[WeekdayWeekendHourItem]


LineQualitySortBy = Literal[
    "non_linear_ratio",
    "avg_stop_spacing_m",
    "distance_km",
    "stop_count",
]
SortOrder = Literal["desc", "asc"]


class BucketCountItem(AnalyticsSchema):
    label: str
    count: int
    share: float


class LineQualityItem(AnalyticsSchema):
    line_id: int
    line_name: str
    amap_name: str
    amap_type: str | None = None
    start_stop_name: str | None = None
    end_stop_name: str | None = None
    loop_flag: bool | None = None
    distance_km: float
    distance_source: Literal["amap", "polyline"]
    straight_distance_km: float | None = None
    non_linear_ratio: float | None = None
    stop_count: int
    avg_stop_spacing_m: float | None = None
    min_stop_spacing_m: float | None = None
    max_stop_spacing_m: float | None = None


class LineQualityGroupItem(AnalyticsSchema):
    group_key: str
    line_name: str
    amap_type: str | None = None
    city_code: str | None = None
    direction_count: int
    loop_flag: bool | None = None
    avg_distance_km: float
    avg_straight_distance_km: float | None = None
    non_linear_ratio: float | None = None
    max_non_linear_ratio: float | None = None
    avg_stop_count: float
    avg_stop_spacing_m: float | None = None
    min_stop_spacing_m: float | None = None
    max_stop_spacing_m: float | None = None
    directions: list[LineQualityItem]


class LineQualityResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    amap_type: str | None = None
    city_code: str | None = None
    total_lines: int
    total_directions: int
    valid_ratio_lines: int
    excluded_loop_lines: int
    excluded_short_or_incomplete_lines: int
    avg_non_linear_ratio: float | None = None
    high_detour_line_count: int
    high_detour_share: float
    valid_spacing_lines: int
    avg_stop_spacing_m: float | None = None
    ratio_buckets: list[BucketCountItem]
    spacing_buckets: list[BucketCountItem]
    items: list[LineQualityGroupItem]


class ServiceCoverageHourItem(AnalyticsSchema):
    hour: int
    operating_line_count: int
    covered_stop_count: int
    operating_ratio: float


class ServiceCoverageResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    amap_type: str | None = None
    city_code: str | None = None
    total_lines: int
    total_directions: int
    valid_time_lines: int
    missing_time_lines: int
    overnight_lines: int
    peak_hour: int | None = None
    peak_line_count: int
    night_covered_lines: int
    items: list[ServiceCoverageHourItem]


class LineAttributesResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    amap_type: str | None = None
    city_code: str | None = None
    total_lines: int
    total_directions: int
    available_types: list[str]
    by_type: list[BucketCountItem]
    by_company: list[BucketCountItem]
    by_fare_mode: list[BucketCountItem]
    by_distance_bucket: list[BucketCountItem]
    by_loop_flag: list[BucketCountItem]
