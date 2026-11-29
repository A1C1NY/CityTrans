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


class LinePopularityItem(AnalyticsSchema):
    line_id: int
    line_name: str
    detail_view_count: int = Field(description="线路详情访问次数")
    unique_user_count: int


class LinePopularityResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric_name: Literal["线路详情访问次数"] = "线路详情访问次数"
    items: list[LinePopularityItem]


class LineViewDistributionResponse(AnalyticsSchema):
    data_source: Literal["database"] = "database"
    metric_name: Literal["线路详情访问次数"] = "线路详情访问次数"
    line_id: int
    line_name: str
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


class FavoriteConversionItem(AnalyticsSchema):
    target_id: int
    target_name: str
    detail_view_count: int
    unique_viewer_count: int
    favorite_count: int
    favorited_viewer_count: int
    conversion_rate: float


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
    actor_scope: ActorScope
    weekday_days: int
    weekend_days: int
    weekday_total_views: int
    weekend_total_views: int
    weekday_daily_avg: float
    weekend_daily_avg: float
    items: list[WeekdayWeekendHourItem]
